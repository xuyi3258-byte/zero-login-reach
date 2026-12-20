"""统一 HTTP 层：SSRF 校验、手动重定向逐跳复查、响应大小上限、退避重试。

无 Cookie、无登录头。User-Agent 是普通浏览器标识（公开接口的通行做法），
不做指纹伪装类对抗。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from urllib.parse import urljoin

import requests

from .resilience import backoff_delay
from .safety import UnsafeUrlError, assert_public_url

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36"
)


class ResponseTooLargeError(ValueError):
    """响应超限：不可重试，避免反复下载大文件。"""


@dataclass
class HttpResult:
    status: int
    content: bytes
    url: str
    headers: dict = field(default_factory=dict)
    attempts: int = 1

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


def _parse_retry_after(headers: dict) -> float | None:
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        pass
    # Retry-After 也可能是 HTTP 日期格式
    try:
        from email.utils import parsedate_to_datetime
        when = parsedate_to_datetime(value)
        return max(0.0, when.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return None


def _single_request(session, url, params, headers, timeout, max_bytes, max_redirects):
    current = url
    for _ in range(max_redirects + 1):
        assert_public_url(current)
        response = session.get(
            current, params=params, headers=headers, timeout=timeout,
            allow_redirects=False, stream=True,
        )
        params = None  # 参数只带第一跳
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location")
            response.close()
            if not location:
                return HttpResult(response.status_code, b"", current, dict(response.headers))
            current = urljoin(current, location)
            continue
        chunks, total = [], 0
        deadline = time.monotonic() + timeout  # 总时限，防慢速滴流无限拖
        for chunk in response.iter_content(chunk_size=65536):
            if time.monotonic() > deadline:
                response.close()
                raise TimeoutError(f"响应超过总时限 {timeout} 秒")
            total += len(chunk)
            if total > max_bytes:
                response.close()
                raise ResponseTooLargeError(
                    f"响应超过大小上限 {max_bytes} 字节，已放弃（不重试）")
            chunks.append(chunk)
        return HttpResult(
            response.status_code, b"".join(chunks), current, dict(response.headers)
        )
    raise ValueError(f"重定向超过 {max_redirects} 跳")


def http_get(url: str, cfg: dict, params: dict | None = None,
             headers: dict | None = None, session=None, sleep=time.sleep) -> HttpResult:
    """带退避重试的 GET。412/403 等风控状态不重试，立即返回给上层回退/熔断。"""
    session = session or requests.Session()
    merged_headers = {"User-Agent": USER_AGENT}
    merged_headers.update(headers or {})
    timeout = cfg.get("timeout_seconds", 20)
    max_bytes = cfg.get("max_response_bytes", 2097152)
    max_redirects = cfg.get("max_redirects", 5)
    retry_cfg = cfg.get("retry", {})
    max_retries = retry_cfg.get("max_retries", 2)
    retry_statuses = set(retry_cfg.get("retry_statuses", [429, 500, 502, 503, 504]))
    no_retry_statuses = set(retry_cfg.get("no_retry_statuses", [401, 403, 404, 412]))

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            result = _single_request(
                session, url, params, merged_headers, timeout, max_bytes, max_redirects
            )
        except (UnsafeUrlError, ResponseTooLargeError):
            raise
        except (requests.RequestException, ValueError, TimeoutError) as exc:
            last_error = exc
            if attempt < max_retries:
                sleep(backoff_delay(attempt, cfg))
                continue
            raise
        result.attempts = attempt + 1
        if result.status in no_retry_statuses:
            return result
        if result.status in retry_statuses and attempt < max_retries:
            sleep(backoff_delay(attempt, cfg, _parse_retry_after(result.headers)))
            continue
        return result
    raise last_error or RuntimeError("http_get 未知失败")  # pragma: no cover


def diagnose_status(status: int) -> str:
    """把状态码翻译成人话诊断与下一步。"""
    if status == 200:
        return "正常"
    if status == 412:
        return "IP 风控（412）：平台拦的是出口 IP 信誉，不是请求格式。停下等待、降低频率，不要硬冲；换网络环境通常可恢复。"
    if status == 429:
        return "限流（429）：请求太频繁。等一段时间再试，本工具已自动退避并限频。"
    if status in (401, 403):
        return f"拒绝访问（{status}）：可能接口已改为需要登录，或 IP 被拒。零登录设计下不尝试绕过；若持续出现，可能是接口变更，请报 issue。"
    if status == 404:
        return "接口不存在（404）：多半是平台改版下线了旧接口。检查 channels.json 是否有新版规则，或报 issue。"
    if status >= 500:
        return f"平台服务端错误（{status}）：与本工具无关，稍后重试。"
    return f"未预期状态码 {status}：若持续出现，请带上 doctor 输出报 issue。"

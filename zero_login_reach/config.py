"""加载 channels.json 规则参数（与代码分离）。

查找顺序：环境变量 ZLR_CHANNELS_JSON > 项目根目录 channels.json >
包内 channels.json。改接口/超时/限频/缓存 TTL 只需改 JSON。
规则文件只随版本发布，绝不远程自动下发（见 README / SECURITY.md）。

加载时做 schema 校验：结构、类型、取值范围不对时抛 ConfigError，
消息用大白话指出是哪个字段、期望什么、实际是什么，一次列全所有
问题，方便改 JSON 的人一次修完，而不是运行时才崩在深处。
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
from pathlib import Path
from urllib.parse import urlparse

_PACKAGE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _PACKAGE_DIR.parent

SUPPORTED_CONFIG_VERSION = 1


class ConfigError(ValueError):
    """channels.json 不合法。消息是给人看的，可直接展示，不要打栈。"""


def _candidate_paths() -> list[Path]:
    paths = []
    env = os.environ.get("ZLR_CHANNELS_JSON")
    if env:
        paths.append(Path(env))
    paths.append(_PROJECT_ROOT / "channels.json")
    paths.append(_PACKAGE_DIR / "channels.json")
    # 注意：不查当前目录——在不可信目录运行时不能被陌生 channels.json 劫持规则。
    return paths


def load_config(path: str | Path | None = None) -> dict:
    candidates = [Path(path)] if path else _candidate_paths()
    for candidate in candidates:
        if candidate.is_file():
            with candidate.open(encoding="utf-8") as fh:
                try:
                    config = json.load(fh)
                except json.JSONDecodeError as exc:
                    raise ConfigError(
                        f"channels.json 格式错误（{candidate}）：{exc}。"
                        "请检查 JSON 语法，或恢复仓库原版文件。") from exc
            return validate_config(config, source=str(candidate))
    raise FileNotFoundError(
        "找不到 channels.json（规则参数文件）。请在项目根目录运行，"
        "或用 ZLR_CHANNELS_JSON 指定路径。"
    )


# ---------------------------------------------------------------------------
# schema 校验
#
# 设计取舍：
# - 未知字段直接报错（下划线开头的注释字段除外）。拼写错的字段名
#   （如 timout_seconds）若被静默忽略，用户会以为改生效了，其实没有。
# - 数值都给上下限：防止把超时改成负数、把响应上限改成天文数字
#   吃爆内存之类的误填。范围留了足够余量，正常调参不会撞。
# - headers 里禁止 Cookie / Authorization：零登录是本项目红线，
#   配置文件也不许把登录态塞进来。
# ---------------------------------------------------------------------------

_CHANNEL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_FORBIDDEN_HEADERS = {"cookie", "authorization", "proxy-authorization"}

# 标量字段：名字 -> (类型说明, 最小值, 最大值, 是否必须整数)
_SCALAR_FIELDS = {
    "timeout_seconds": ("秒数", 0, 600, False),
    "max_response_bytes": ("字节数", 1024, 100 * 1024 * 1024, True),
    "max_redirects": ("次数", 0, 20, True),
}

# 嵌套块：名字 -> {子字段: (类型说明, 最小值, 最大值, 是否必须整数)}
_BLOCK_FIELDS = {
    "cache": {"ttl_seconds": ("秒数", 0, 7 * 86400, False)},
    "rate_limit": {"min_interval_seconds": ("秒数", 0, 3600, False)},
    "circuit_breaker": {
        "failure_threshold": ("次数", 1, 100, True),
        "cooldown_seconds": ("秒数", 0, 86400, False),
    },
    "retry": {
        "max_retries": ("次数", 0, 10, True),
        "base_delay_seconds": ("秒数", 0, 60, False),
        "max_delay_seconds": ("秒数", 0, 600, False),
    },
}

_STATUS_LIST_FIELDS = ("retry_statuses", "no_retry_statuses")

_CHANNEL_FIELDS = (
    set(_SCALAR_FIELDS) | set(_BLOCK_FIELDS)
    | {"description", "headers", "endpoints"}
)


def _type_name(value) -> str:
    if isinstance(value, bool):
        return "布尔值"
    if isinstance(value, str):
        return f"字符串 {value!r}"
    if isinstance(value, (int, float)):
        return f"数字 {value!r}"
    if isinstance(value, list):
        return "列表"
    if isinstance(value, dict):
        return "对象"
    if value is None:
        return "null"
    return type(value).__name__


def _check_number(errors: list[str], path: str, value, spec) -> None:
    label, low, high, integer = spec
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{path}：应为{label}（数字），实际是{_type_name(value)}")
        return
    if not math.isfinite(value):
        errors.append(f"{path}：应为有限的{label}，实际是 {value!r}")
        return
    if integer and int(value) != value:
        errors.append(f"{path}：应为整数（{label}），实际是 {value!r}")
        return
    # timeout_seconds / ttl 等下限 0 的字段：0 本身的含义见各处注释，
    # 但 timeout 为 0 会让请求立刻超时，属于误填，单独拦。
    if path.endswith("timeout_seconds") and value <= 0:
        errors.append(f"{path}：超时必须大于 0 秒，实际是 {value!r}")
        return
    if not low <= value <= high:
        errors.append(f"{path}：应在 {low} 到 {high} 之间（{label}），实际是 {value!r}")


def _check_unknown(errors: list[str], path: str, obj: dict, allowed: set) -> None:
    for key in obj:
        if key.startswith("_"):
            continue  # _comment 之类的注释字段，随意写
        if key not in allowed:
            errors.append(
                f"{path}.{key}：没有这个字段（是不是拼写错了？）。"
                f"可用字段：{', '.join(sorted(allowed))}")


def _validate_headers(errors: list[str], path: str, headers) -> None:
    if not isinstance(headers, dict):
        errors.append(f"{path}：应为对象（请求头名到值的映射），实际是{_type_name(headers)}")
        return
    for name, value in headers.items():
        if not _HEADER_NAME_RE.match(name):
            errors.append(f"{path}：请求头名 {name!r} 不合法")
            continue
        if name.lower() in _FORBIDDEN_HEADERS:
            errors.append(
                f"{path}.{name}：零登录设计禁止在配置里放 {name} 头"
                "（不接受 Cookie / 登录凭据，见 SECURITY.md）")
            continue
        if not isinstance(value, str) or "\r" in value or "\n" in value:
            errors.append(f"{path}.{name}：应为单行字符串，实际是{_type_name(value)}")


def _validate_endpoints(errors: list[str], path: str, endpoints) -> None:
    if not isinstance(endpoints, list) or not endpoints:
        errors.append(f"{path}：应为非空列表（至少一个接口），实际是{_type_name(endpoints)}")
        return
    for index, endpoint in enumerate(endpoints):
        epath = f"{path}[{index}]"
        if not isinstance(endpoint, dict):
            errors.append(f"{epath}：应为对象，实际是{_type_name(endpoint)}")
            continue
        _check_unknown(errors, epath, endpoint, {"name", "url", "parser", "params"})
        for field in ("name", "url", "parser"):
            if not isinstance(endpoint.get(field), str) or not endpoint[field].strip():
                errors.append(f"{epath}.{field}：应为非空字符串，"
                              f"实际是{_type_name(endpoint.get(field))}")
        url = endpoint.get("url")
        if isinstance(url, str) and url.strip():
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                errors.append(f"{epath}.url：只接受 http/https 接口地址，实际是 {url!r}")
            elif parsed.username or parsed.password:
                errors.append(f"{epath}.url：接口地址里不许带账号密码（零登录）")
        params = endpoint.get("params", {})
        if not isinstance(params, dict):
            errors.append(f"{epath}.params：应为对象，实际是{_type_name(params)}")
        else:
            for key, value in params.items():
                if not isinstance(value, (str, int, float, bool)):
                    errors.append(f"{epath}.params.{key}：应为字符串或数字，"
                                  f"实际是{_type_name(value)}")


def _validate_channel_block(errors: list[str], path: str, block) -> None:
    """校验 defaults 或某个渠道的配置块（两者字段集相同）。"""
    if not isinstance(block, dict):
        errors.append(f"{path}：应为对象，实际是{_type_name(block)}")
        return
    _check_unknown(errors, path, block, _CHANNEL_FIELDS)
    for field, spec in _SCALAR_FIELDS.items():
        if field in block:
            _check_number(errors, f"{path}.{field}", block[field], spec)
    for block_name, sub_fields in _BLOCK_FIELDS.items():
        if block_name not in block:
            continue
        sub = block[block_name]
        sub_path = f"{path}.{block_name}"
        if not isinstance(sub, dict):
            errors.append(f"{sub_path}：应为对象，实际是{_type_name(sub)}")
            continue
        allowed = set(sub_fields)
        if block_name == "retry":
            allowed |= set(_STATUS_LIST_FIELDS)
        _check_unknown(errors, sub_path, sub, allowed)
        for field, spec in sub_fields.items():
            if field in sub:
                _check_number(errors, f"{sub_path}.{field}", sub[field], spec)
        if block_name == "retry":
            _validate_retry(errors, sub_path, sub)
    if "description" in block and not isinstance(block["description"], str):
        errors.append(f"{path}.description：应为字符串，"
                      f"实际是{_type_name(block['description'])}")
    if "headers" in block:
        _validate_headers(errors, f"{path}.headers", block["headers"])
    if "endpoints" in block:
        _validate_endpoints(errors, f"{path}.endpoints", block["endpoints"])


def _validate_retry(errors: list[str], path: str, retry: dict) -> None:
    seen: dict[str, set] = {}
    for field in _STATUS_LIST_FIELDS:
        if field not in retry:
            continue
        value = retry[field]
        if not isinstance(value, list):
            errors.append(f"{path}.{field}：应为 HTTP 状态码列表，"
                          f"实际是{_type_name(value)}")
            continue
        codes = set()
        for code in value:
            if isinstance(code, bool) or not isinstance(code, int) \
                    or not 100 <= code <= 599:
                errors.append(f"{path}.{field}：状态码应为 100 到 599 的整数，"
                              f"实际有 {code!r}")
            else:
                codes.add(code)
        seen[field] = codes
    overlap = seen.get("retry_statuses", set()) & seen.get("no_retry_statuses", set())
    if overlap:
        errors.append(f"{path}：状态码 {sorted(overlap)} 同时出现在 retry_statuses "
                      "和 no_retry_statuses 里，到底重不重试说不清，请只留一处")
    base = retry.get("base_delay_seconds")
    cap = retry.get("max_delay_seconds")
    if isinstance(base, (int, float)) and isinstance(cap, (int, float)) \
            and not isinstance(base, bool) and not isinstance(cap, bool) \
            and math.isfinite(base) and math.isfinite(cap) and base > cap:
        errors.append(f"{path}：base_delay_seconds（{base}）比 "
                      f"max_delay_seconds（{cap}）还大，退避上限形同虚设")


def validate_config(config, source: str = "channels.json") -> dict:
    """校验 channels.json 的结构/类型/范围。合法则原样返回 config。

    不合法抛 ConfigError，消息逐条列出字段路径和问题（最多 20 条）。
    """
    errors: list[str] = []
    if not isinstance(config, dict):
        raise ConfigError(
            f"{source} 顶层应为对象（{{...}}），实际是{_type_name(config)}。"
            "请恢复仓库原版文件，或对照原版检查。")
    _check_unknown(errors, "顶层", config, {"version", "defaults", "channels"})
    version = config.get("version")
    if version is not None:
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            errors.append(f"version：应为正整数，实际是{_type_name(version)}")
        elif version > SUPPORTED_CONFIG_VERSION:
            errors.append(
                f"version：配置文件版本 {version} 比本工具支持的 "
                f"{SUPPORTED_CONFIG_VERSION} 新，请先升级工具再用这份配置")
    if "defaults" in config:
        _validate_channel_block(errors, "defaults", config["defaults"])
    channels = config.get("channels")
    if not isinstance(channels, dict) or not channels:
        errors.append(f"channels：应为非空对象（至少一个渠道），"
                      f"实际是{_type_name(channels)}")
    else:
        for name, block in channels.items():
            if not _CHANNEL_NAME_RE.match(name):
                errors.append(f"channels.{name}：渠道名只许小写字母、数字和连字符")
                continue
            _validate_channel_block(errors, f"channels.{name}", block)
    if errors:
        shown = errors[:20]
        lines = "\n".join(f"  - {item}" for item in shown)
        extra = f"\n  ……另外还有 {len(errors) - 20} 处，先改上面这些。" \
            if len(errors) > 20 else ""
        raise ConfigError(
            f"{source} 配置不合法，共 {len(errors)} 处问题：\n{lines}{extra}\n"
            "改好后重试，或恢复仓库原版 channels.json。")
    return config


def _deep_merge(base: dict, override: dict) -> dict:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def channel_config(config: dict, channel: str) -> dict:
    """返回某渠道的生效配置：defaults 与渠道覆盖深合并。"""
    defaults = config.get("defaults", {})
    override = config.get("channels", {}).get(channel, {})
    return _deep_merge(defaults, override)


def state_dir() -> Path:
    """缓存/熔断/限频状态目录。可用 ZLR_STATE_DIR 覆盖（测试隔离用）。"""
    env = os.environ.get("ZLR_STATE_DIR")
    if env:
        path = Path(env)
    elif os.name == "nt":
        path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "zero-login-reach"
    else:
        path = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "zero-login-reach"
    path.mkdir(parents=True, exist_ok=True)
    return path

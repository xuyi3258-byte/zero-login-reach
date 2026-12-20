"""YouTube 搜索/字幕：走 yt-dlp，强制 --ignore-config + 环境隔离。

三层防登录态泄入（零登录红线，见 SECURITY.md）：
1. --ignore-config：不拾取任何用户级 yt-dlp 配置文件（含 Cookie 设置）。
2. 环境隔离：子进程的 HOME / XDG_* / APPDATA 等指向一次性临时空目录，
   yt-dlp 即使想读 ~/.config/yt-dlp、~/.netrc、浏览器资料目录也读不到
   真实的那份；登录相关的环境变量（YTDLP_*、*COOKIE* 等）直接清掉。
3. 参数注入防护：视频链接只接受 http(s) URL，且位置参数前加 --。

本模块永不传 Cookie/登录参数。Node 是 yt-dlp 处理 YouTube 的可选依赖，
缺失时 doctor 会报告，渠道可能降级。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

# 子进程环境里要清掉的变量：登录态 + 能往 yt-dlp/Node 进程里注入代码的。
# 用黑名单而非白名单，是为了不破坏现有行为：代理变量（http_proxy 等）、
# CA 变量（SSL_CERT_FILE 等）和 PATH/LANG/TZ 都原样保留，证书校验照常。
_STRIPPED_ENV_EXACT = {
    "NETRC",            # 指向凭据文件
    "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",  # 往 yt-dlp 进程注入代码
    "NODE_OPTIONS",     # 往 Node（JS runtime）进程注入代码
}
_STRIPPED_ENV_PREFIXES = ("YTDLP_",)       # yt-dlp 自己的环境配置通道
_STRIPPED_ENV_SUBSTRINGS = ("COOKIE",)     # 任何带 Cookie 的变量


def build_ytdlp_env(base: Mapping | None = None,
                    home: str | Path | None = None) -> dict:
    """构造 yt-dlp 子进程的环境变量（纯函数，方便测试）。

    base 缺省取 os.environ；home 给定时把 HOME/XDG_*/APPDATA 等
    指向该目录（调用方负责它存在且为空），不给则只做变量清理。
    """
    env = {}
    for key, value in (os.environ if base is None else base).items():
        upper = key.upper()
        if upper in _STRIPPED_ENV_EXACT:
            continue
        if upper.startswith(_STRIPPED_ENV_PREFIXES):
            continue
        if any(part in upper for part in _STRIPPED_ENV_SUBSTRINGS):
            continue
        env[key] = value
    if home is not None:
        root = Path(home)
        env["HOME"] = str(root)
        env["XDG_CONFIG_HOME"] = str(root / "config")
        env["XDG_CACHE_HOME"] = str(root / "cache")
        env["XDG_DATA_HOME"] = str(root / "data")
        # Windows 上 yt-dlp 的配置/缓存搜索走这几个变量，一并隔离。
        env["USERPROFILE"] = str(root)
        env["APPDATA"] = str(root / "config")
        env["LOCALAPPDATA"] = str(root / "cache")
    return env


@contextmanager
def _isolated_ytdlp_env():
    """一次性临时空 HOME，退出时整目录删除，不留痕迹。"""
    with tempfile.TemporaryDirectory(prefix="zlr-ytdlp-") as tmp:
        root = Path(tmp)
        for sub in ("config", "cache", "data"):
            (root / sub).mkdir()
        yield build_ytdlp_env(home=root)


def find_ytdlp() -> str | None:
    """优先用当前 venv 里的 yt-dlp（跨平台路径），其次 PATH。"""
    scripts_dir = Path(sys.executable).parent
    for name in ("yt-dlp.exe", "yt-dlp"):
        candidate = scripts_dir / name
        if candidate.is_file():
            return str(candidate)
    return shutil.which("yt-dlp")


def ytdlp_version() -> str | None:
    exe = find_ytdlp()
    if not exe:
        return None
    try:
        with _isolated_ytdlp_env() as env:
            proc = subprocess.run([exe, "--ignore-config", "--version"],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() or None


def node_version() -> str | None:
    exe = shutil.which("node")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() or None


def _run_ytdlp(args: list[str], timeout: float, runner=subprocess.run):
    exe = find_ytdlp()
    if not exe:
        raise RuntimeError("找不到 yt-dlp：请先运行 install 脚本，或 pip install yt-dlp")
    cmd = [exe, "--ignore-config", "--no-warnings"]
    if shutil.which("node"):
        cmd += ["--js-runtimes", "node"]
    cmd += args
    with _isolated_ytdlp_env() as env:
        return runner(cmd, capture_output=True, text=True, encoding="utf-8",
                      errors="replace", timeout=timeout, env=env)


def _diagnose_stderr(stderr: str) -> str:
    text = (stderr or "").lower()
    if "certificate_verify_failed" in text or "ssl" in text:
        return ("TLS 证书校验失败：多半在企业/代理的 TLS 拦截环境。"
                "把代理 CA 追加进 .venv 的 certifi cacert.pem（见 README），"
                "不要关闭证书校验。其他渠道不受影响。")
    if "429" in text or "too many requests" in text:
        return "YouTube 限流（429）：等一段时间再试，降低频率，不要硬冲。"
    if "sign in" in text or "login" in text or "bot" in text:
        return ("YouTube 要求登录/机器人验证：零登录设计下不尝试绕过。"
                "可稍后重试、更新 yt-dlp，或换网络环境。")
    if "unavailable" in text or "private" in text:
        return "视频不可用/私密/已删除，与工具无关。"
    return "yt-dlp 执行失败：先跑 update-check 看 yt-dlp 是否过旧，持续失败请带 doctor 输出报 issue。"


def _validate_video_url(url: str) -> str | None:
    """只接受 http(s) URL。挡 yt-dlp 参数注入：url 若以 -- 开头会被
    yt-dlp 当选项解析（如 --exec/--cookies），Agent 传入的不可信链接
    绝不能走到那一步。返回错误信息或 None。"""
    from urllib.parse import urlparse
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "只接受 http/https 视频链接"
    return None


def search(query: str, limit: int, cfg: dict, runner=subprocess.run) -> dict:
    limit = max(1, min(int(limit), 50))
    timeout = cfg.get("timeout_seconds", 120)
    proc = _run_ytdlp(
        ["--flat-playlist", "--dump-json", "--skip-download", "--",
         f"ytsearch{limit}:{query}"],
        timeout, runner,
    )
    results = []
    for line in proc.stdout.splitlines():
        try:
            video = json.loads(line)
        except ValueError:
            continue
        results.append({
            "title": video.get("title"), "id": video.get("id"),
            "channel": video.get("channel") or video.get("uploader"),
            "url": video.get("url") or video.get("webpage_url"),
        })
    ok = proc.returncode == 0 and bool(results)
    result = {"channel": "youtube-search", "ok": ok, "results": results}
    if not ok:
        result["error"] = _diagnose_stderr(proc.stderr)
        result["stderr_tail"] = (proc.stderr or "").strip()[-300:]
    return result


def subtitles(url: str, lang: str, cfg: dict, runner=subprocess.run) -> dict:
    bad = _validate_video_url(url)
    if bad:
        return {"channel": "youtube-subs", "ok": False, "error": bad}
    timeout = cfg.get("timeout_seconds", 120)
    proc = _run_ytdlp(["--skip-download", "--dump-json", "--", url], timeout, runner)
    if proc.returncode != 0:
        return {"channel": "youtube-subs", "ok": False,
                "error": _diagnose_stderr(proc.stderr),
                "stderr_tail": (proc.stderr or "").strip()[-300:]}
    try:
        info = json.loads(proc.stdout)
    except ValueError:
        return {"channel": "youtube-subs", "ok": False,
                "error": "yt-dlp 输出无法解析（可能已改版），先跑 update-check"}
    if not isinstance(info, dict):
        return {"channel": "youtube-subs", "ok": False, "error": "yt-dlp 输出格式异常"}
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    return {
        "channel": "youtube-subs", "ok": True, "title": info.get("title"),
        "subtitle_langs": sorted(subs.keys()),
        "auto_caption_langs": sorted(auto.keys())[:20],
        "requested_lang_available": lang in subs or lang in auto,
    }

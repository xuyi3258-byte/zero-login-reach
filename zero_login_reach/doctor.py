"""doctor：真实自检环境与每渠道，给人话诊断与下一步。

--offline 只查环境不打平台；默认每渠道发一次轻量公开查询。
渠道彼此独立报告，一个挂不影响其他结论。
"""
from __future__ import annotations

import platform
import sys

from . import __version__
from .channels import bilibili, feeds, youtube
from .channels.base import run_channel
from .config import channel_config
from .resilience import Resilience

# 轻量公开探针（脱敏、无个人信息）
PROBES = {
    "bilibili-search": lambda cfg: bilibili.search("Sky", 1, cfg),
    "youtube-search": lambda cfg: youtube.search("Sky Children of the Light", 1, cfg),
    "rss": lambda cfg: feeds.rss("https://feeds.bbci.co.uk/news/rss.xml", 1, cfg),
    "web": lambda cfg: feeds.web("https://example.com", cfg),
}


def environment_report() -> dict:
    report = {
        "tool_version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "yt_dlp": youtube.ytdlp_version(),
        "node": youtube.node_version(),
        "cookies_or_login": "disabled by design (no cookie/login options anywhere)",
    }
    notes = []
    if sys.version_info < (3, 10):
        notes.append("Python 低于 3.10，不在支持范围，请升级。")
    if not report["yt_dlp"]:
        notes.append("找不到 yt-dlp：YouTube 两渠道不可用，其余渠道不受影响。运行 install 脚本修复。")
    if not report["node"]:
        notes.append("未检测到 Node：YouTube 字幕渠道可能降级（yt-dlp 可选依赖），其余渠道不受影响。")
    report["notes"] = notes
    return report


def run_doctor(config: dict, offline: bool = False) -> dict:
    report = {"environment": environment_report(), "channels": {}}
    if offline:
        report["channels"] = {name: {"checked": False, "note": "offline 模式未打平台"}
                              for name in PROBES}
        return report
    resilience = Resilience()
    for name, probe in PROBES.items():
        cfg = channel_config(config, name)
        try:
            # doctor 也走限频/熔断记账：反复自检不能把平台打到风控
            result = run_channel(name, {"doctor_probe": True}, cfg, resilience,
                                 lambda probe=probe, cfg=cfg: probe(cfg),
                                 use_cache=False)
        except Exception as exc:  # 单渠道异常不拖垮 doctor
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        entry = {"checked": True, "ok": bool(result.get("ok"))}
        if result.get("ok"):
            entry["diagnosis"] = "正常"
            if result.get("endpoint_used"):
                entry["endpoint_used"] = result["endpoint_used"]
        else:
            entry["diagnosis"] = result.get("error", "未知失败")
            entry["next_step"] = (
                "先看诊断：IP风控/限流就等待降频；接口变更/持续 404 就跑 update-check，"
                "仍不行带本报告报 issue。其他渠道不受影响，可先用其他渠道。"
            )
        report["channels"][name] = entry
    healthy = sum(1 for c in report["channels"].values() if c.get("ok"))
    report["summary"] = f"{healthy}/{len(PROBES)} 渠道正常"
    return report

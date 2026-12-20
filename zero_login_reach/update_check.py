"""update-check：检查上游依赖与本项目新版，只提醒、绝不自动更新。

自动更新 = 远程下发代码，与本项目的安全定位冲突（见 README）。
依赖走 PyPI 官方 JSON 接口；本项目版本在配置了仓库地址后走 GitHub Releases，
未配置时如实报告，不猜测。
"""
from __future__ import annotations

import importlib.metadata
import os

import requests

from . import __version__
from .channels.youtube import ytdlp_version

DEPENDENCIES = ["yt-dlp", "requests", "feedparser", "beautifulsoup4"]
PYPI_URL = "https://pypi.org/pypi/{name}/json"


def _installed_version(name: str) -> str | None:
    if name == "yt-dlp":
        return ytdlp_version() or _metadata_version(name)
    return _metadata_version(name)


def _metadata_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _latest_pypi(name: str, getter=requests.get) -> str | None:
    try:
        response = getter(PYPI_URL.format(name=name), timeout=15)
        if response.status_code != 200:
            return None
        return response.json().get("info", {}).get("version")
    except (requests.RequestException, ValueError):
        return None


def _is_newer(latest: str, installed: str) -> bool:
    def parts(v):
        out = []
        for chunk in v.replace("-", ".").split("."):
            digits = "".join(c for c in chunk if c.isdigit())
            out.append(int(digits) if digits else 0)
        return out
    return parts(latest) > parts(installed)


def check_updates(getter=requests.get) -> dict:
    report = {"tool_version": __version__, "dependencies": {}, "auto_update": False}
    for name in DEPENDENCIES:
        installed = _installed_version(name)
        latest = _latest_pypi(name, getter)
        entry = {"installed": installed, "latest": latest}
        if installed and latest and _is_newer(latest, installed):
            entry["hint"] = (
                f"有新版 {latest}。yt-dlp 过旧是 YouTube 渠道失效的常见原因；"
                "确认变更后再手动升级：pip install -U " + name
            )
        elif not installed:
            entry["hint"] = "未安装，运行 install 脚本。"
        report["dependencies"][name] = entry

    repo = os.environ.get("ZLR_REPO")  # 形如 owner/repo，发布后配置
    if repo:
        try:
            response = getter(
                f"https://api.github.com/repos/{repo}/releases/latest", timeout=15
            )
            if response.status_code == 200:
                report["project_latest"] = response.json().get("tag_name")
            else:
                report["project_latest"] = None
                report["project_hint"] = f"查不到发布信息（HTTP {response.status_code}）"
        except (requests.RequestException, ValueError):
            report["project_latest"] = None
            report["project_hint"] = "网络问题，未能检查本项目新版"
    else:
        report["project_latest"] = None
        report["project_hint"] = "未配置项目仓库地址（ZLR_REPO），跳过本项目版本检查"
    report["note"] = "本工具不自动更新：升级前请看 CHANGELOG，确认后再手动执行。"
    return report

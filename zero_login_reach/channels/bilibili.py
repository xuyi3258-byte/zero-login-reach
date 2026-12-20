"""B站公开搜索：多公开接口有序回退（接口列表在 channels.json）。

一个接口被 IP 风控（412）或下线（404）时自动试下一个；
全部失败才报错并给人话诊断。不登录、不带 Cookie。
"""
from __future__ import annotations

import json

from bs4 import BeautifulSoup

from ..http import diagnose_status, http_get


def _clean_title(raw: str) -> str:
    return BeautifulSoup(raw or "", "html.parser").get_text()


def parse_all_v2(payload: dict, limit: int) -> list[dict]:
    videos = []
    for group in ((payload.get("data") or {}).get("result") or []):
        if group.get("result_type") == "video":
            videos = group.get("data") or []
    return [_video_item(item) for item in videos[:limit]]


def parse_search_type(payload: dict, limit: int) -> list[dict]:
    videos = ((payload.get("data") or {}).get("result")) or []
    return [_video_item(item) for item in videos[:limit]]


def _video_item(item) -> dict:
    if not isinstance(item, dict):
        item = {}
    return {
        "title": _clean_title(item.get("title", "")),
        "bvid": item.get("bvid"),
        "author": item.get("author"),
        "play": item.get("play"),
        "url": (f"https://www.bilibili.com/video/{item['bvid']}"
                if item.get("bvid") else None),
    }


PARSERS = {"bilibili_all_v2": parse_all_v2, "bilibili_search_type": parse_search_type}


def search(query: str, limit: int, cfg: dict, getter=http_get) -> dict:
    limit = max(1, min(int(limit), 50))
    endpoints = cfg.get("endpoints") or []
    if not endpoints:
        return {"channel": "bilibili-search", "ok": False,
                "error": "channels.json 未配置 B站接口列表"}
    attempts = []
    for endpoint in endpoints:
        params = {
            key: (value.replace("{query}", query) if isinstance(value, str) else value)
            for key, value in (endpoint.get("params") or {}).items()
        }
        result = getter(endpoint["url"], cfg, params=params, headers=cfg.get("headers"))
        attempts.append({"endpoint": endpoint.get("name"), "status": result.status})
        if result.status != 200:
            continue  # 回退下一个公开接口
        try:
            payload = json.loads(result.text)
            if not isinstance(payload, dict):
                attempts[-1]["error"] = "响应 JSON 结构异常（接口可能已变更）"
                continue
        except ValueError:
            attempts[-1]["error"] = "响应不是 JSON（接口可能已变更）"
            continue
        if payload.get("code") not in (0, None):
            attempts[-1]["error"] = f"接口业务码 {payload.get('code')}: {payload.get('message')}"
            continue
        parser = PARSERS.get(endpoint.get("parser", ""), parse_all_v2)
        return {
            "channel": "bilibili-search", "ok": True,
            "endpoint_used": endpoint.get("name"),
            "results": parser(payload, limit),
            "attempts": attempts,
        }
    last_status = attempts[-1]["status"] if attempts else None
    # 全部 200 但业务码异常时 diagnose_status(200) 会误报「正常」，
    # 优先用 attempts 里记录的真实错误。
    detail = next((a["error"] for a in reversed(attempts) if a.get("error")), None)
    return {
        "channel": "bilibili-search", "ok": False,
        "attempts": attempts,
        "error": detail or (diagnose_status(last_status) if last_status else "所有接口均失败"),
    }

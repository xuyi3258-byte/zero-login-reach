"""RSS/Atom 解析与网页正文抽取。任意 URL 先过 SSRF 防护（http 层）。"""
from __future__ import annotations

import feedparser
from bs4 import BeautifulSoup

from ..http import diagnose_status, http_get


def rss(url: str, limit: int, cfg: dict, getter=http_get) -> dict:
    limit = max(1, min(int(limit), 100))
    result = getter(url, cfg)
    if result.status != 200:
        return {"channel": "rss", "ok": False, "status": result.status,
                "error": diagnose_status(result.status)}
    feed = feedparser.parse(result.content)
    if feed.bozo and not feed.entries:
        return {"channel": "rss", "ok": False,
                "error": "订阅源解析失败：可能不是 RSS/Atom，或源已变更。"}
    return {
        "channel": "rss", "ok": True,
        "feed_title": feed.feed.get("title"),
        "results": [
            {"title": entry.get("title"), "link": entry.get("link"),
             "published": entry.get("published")}
            for entry in feed.entries[:limit]
        ],
    }


def web(url: str, cfg: dict, getter=http_get) -> dict:
    result = getter(url, cfg)
    if result.status != 200:
        return {"channel": "web", "ok": False, "status": result.status,
                "error": diagnose_status(result.status)}
    soup = BeautifulSoup(result.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    return {
        "channel": "web", "ok": True, "status": result.status,
        "final_url": result.url,
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "text_preview": text[:2000],
        "note": "静态 HTML 抽取；JS 渲染的页面拿不到全文，需用浏览器类工具。",
    }

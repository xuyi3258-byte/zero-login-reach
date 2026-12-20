"""命令行入口。

用法示例：
  python -m zero_login_reach doctor [--offline]
  python -m zero_login_reach bilibili-search "光遇 Sky" -n 5
  python -m zero_login_reach youtube-search "Sky Children of the Light" -n 5
  python -m zero_login_reach youtube-subs "https://www.youtube.com/watch?v=..." --lang en
  python -m zero_login_reach rss "https://example.com/feed.xml" -n 5
  python -m zero_login_reach web "https://example.com/page"
  python -m zero_login_reach update-check
  python -m zero_login_reach mcp   # stdio MCP server（供 Claude/Cursor 等接入）

查询必须公开、脱敏：不要带个人信息、内部项目细节、内部地址。
"""
from __future__ import annotations

import argparse
import json
import sys

from . import force_utf8_stdio
from .channels import bilibili, feeds, youtube
from .channels.base import run_channel
from .config import ConfigError, channel_config, load_config
from .doctor import run_doctor
from .resilience import Resilience
from .update_check import check_updates


def _positive_limit(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 100:
        raise argparse.ArgumentTypeError("-n 须在 1..100 之间")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zero-login-reach",
        description="零登录只读公开信息检索：B站搜索 / YouTube 搜索与字幕 / RSS / 网页正文。"
                    "无 Cookie、无登录、无 API key。查询请保持公开脱敏。",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("bilibili-search", "youtube-search"):
        item = sub.add_parser(name)
        item.add_argument("query")
        item.add_argument("-n", type=_positive_limit, default=5)
        item.add_argument("--no-cache", action="store_true")
    subs = sub.add_parser("youtube-subs")
    subs.add_argument("url")
    subs.add_argument("--lang", default="en")
    subs.add_argument("--no-cache", action="store_true")
    rss = sub.add_parser("rss")
    rss.add_argument("url")
    rss.add_argument("-n", type=_positive_limit, default=5)
    rss.add_argument("--no-cache", action="store_true")
    web = sub.add_parser("web")
    web.add_argument("url")
    web.add_argument("--no-cache", action="store_true")
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--offline", action="store_true", help="只查环境，不打平台")
    sub.add_parser("update-check")
    sub.add_parser("mcp", help="以 stdio MCP server 模式运行（JSON-RPC over stdio）")
    return parser


def main(argv: list[str] | None = None) -> int:
    force_utf8_stdio()  # Windows 默认编码写中文 JSON/帮助会崩，入口先强制 UTF-8
    args = build_parser().parse_args(argv)
    if args.cmd == "mcp":
        # MCP 模式 stdout 只出协议 JSON，配置加载/日志全走 mcp_server 内部（stderr）
        from .mcp_server import serve_stdio

        return serve_stdio()
    try:
        config = load_config()
    except (ConfigError, FileNotFoundError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False, indent=1))
        return 1
    resilience = Resilience()

    def run(name, fetch_args, fetch):
        cfg = channel_config(config, name)
        return run_channel(name, fetch_args, cfg, resilience,
                           lambda: fetch(cfg), use_cache=not args.no_cache)

    if args.cmd == "doctor":
        result = run_doctor(config, offline=args.offline)
    elif args.cmd == "update-check":
        result = check_updates()
    elif args.cmd == "bilibili-search":
        result = run("bilibili-search", {"query": args.query, "n": args.n},
                     lambda cfg: bilibili.search(args.query, args.n, cfg))
    elif args.cmd == "youtube-search":
        result = run("youtube-search", {"query": args.query, "n": args.n},
                     lambda cfg: youtube.search(args.query, args.n, cfg))
    elif args.cmd == "youtube-subs":
        result = run("youtube-subs", {"url": args.url, "lang": args.lang},
                     lambda cfg: youtube.subtitles(args.url, args.lang, cfg))
    elif args.cmd == "rss":
        result = run("rss", {"url": args.url, "n": args.n},
                     lambda cfg: feeds.rss(args.url, args.n, cfg))
    elif args.cmd == "web":
        result = run("web", {"url": args.url},
                     lambda cfg: feeds.web(args.url, cfg))
    else:  # pragma: no cover
        result = {"ok": False, "error": f"未知命令 {args.cmd}"}

    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())

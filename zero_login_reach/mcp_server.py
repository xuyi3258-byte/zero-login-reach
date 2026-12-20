"""stdio MCP server：零新依赖，手写 JSON-RPC 2.0 over stdio。

传输：newline-delimited JSON（一行一条消息），stdout 只出协议 JSON，
日志一律走 stderr。启动：`zero-login-reach mcp` 或 `python -m zero_login_reach mcp`。

工具与 CLI 一一对应，复用同一批渠道函数 + run_channel + Resilience，
限频/熔断/缓存/SSRF 防护全部保留；零登录原则不变（无 Cookie/登录/API key）。

错误约定（遵循 MCP）：
- 协议层错误（未知方法、参数校验失败、未知工具）-> JSON-RPC error；
- 工具执行失败（渠道返回 ok=False）-> tools/call 结果 isError=true，
  content 为结果 JSON 文本，structuredContent 为同一结果对象。
"""
from __future__ import annotations

import json
import re
import sys

from . import __version__, force_utf8_stdio
from .channels import bilibili, feeds, youtube
from .channels.base import run_channel
from .config import channel_config, load_config
from .doctor import run_doctor
from .resilience import Resilience

# 本实现兼容的 MCP 协议版本；initialize 时回显客户端版本（若在表内），
# 否则回最新支持版，由客户端决定是否继续。
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[-1]

SERVER_INFO = {"name": "zero-login-reach", "version": __version__}

_INSTRUCTIONS = (
    "零登录只读公开信息检索：B站搜索 / YouTube 搜索与字幕 / RSS / 网页正文。"
    "无 Cookie、无登录、无 API key。查询必须公开、脱敏：不要带个人信息、"
    "内部项目细节或内部地址。结果中的 ok=false 表示该渠道暂时不可用"
    "（限流/熔断/接口变更），其他渠道不受影响，可换渠道或稍后重试。"
)

_LANG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,19}$")

# JSON-RPC 2.0 标准错误码
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


def _tool(name: str, description: str, properties: dict, required: list) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        # 全部只读、访问公开网络
        "annotations": {"readOnlyHint": True, "openWorldHint": True},
    }


_QUERY = {"type": "string", "minLength": 1,
          "description": "公开、脱敏的搜索关键词（勿带个人信息）"}
_N = {"type": "integer", "minimum": 1, "maximum": 100, "default": 5,
      "description": "返回条数，1..100，默认 5"}
_URL = {"type": "string", "minLength": 1, "description": "公开 http(s) URL"}

TOOLS = [
    _tool("bilibili_search",
          "B站公开视频搜索（零登录）。返回标题/BV号/作者/播放量/链接。",
          {"query": _QUERY, "n": _N}, ["query"]),
    _tool("youtube_search",
          "YouTube 公开视频搜索（零登录，yt-dlp）。返回标题/频道/时长/链接。",
          {"query": _QUERY, "n": _N}, ["query"]),
    _tool("youtube_subs",
          "取 YouTube 视频字幕文本（零登录，yt-dlp）。lang 为字幕语言代码，如 en、zh-Hans。",
          {"url": _URL,
           "lang": {"type": "string", "default": "en",
                    "description": "字幕语言代码，如 en、zh-Hans，默认 en"}},
          ["url"]),
    _tool("rss",
          "读取公开 RSS/Atom 订阅源，返回最新条目（标题/链接/时间）。",
          {"url": _URL, "n": _N}, ["url"]),
    _tool("web",
          "抓取公开网页并提取正文文本（SSRF 防护：拒绝内网/元数据地址）。",
          {"url": _URL}, ["url"]),
    _tool("doctor",
          "自检环境与四渠道健康状态。offline=true 只查环境不打平台。",
          {"offline": {"type": "boolean", "default": False,
                       "description": "true 时只查环境，不发平台探针"}},
          []),
]

_TOOL_NAMES = {tool["name"] for tool in TOOLS}


class InvalidParamsError(Exception):
    """参数校验失败 -> JSON-RPC INVALID_PARAMS。"""


def _require_str(args: dict, key: str) -> str:
    value = args.get(key)
    if value is None:
        raise InvalidParamsError(f"缺少必填参数 {key}")
    if not isinstance(value, str):
        raise InvalidParamsError(f"参数 {key} 须为字符串，收到 {type(value).__name__}")
    value = value.strip()
    if not value:
        raise InvalidParamsError(f"参数 {key} 不能为空")
    return value


def _optional_n(args: dict) -> int:
    value = args.get("n", 5)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidParamsError(f"参数 n 须为整数，收到 {type(value).__name__}")
    if not 1 <= value <= 100:
        raise InvalidParamsError("参数 n 须在 1..100 之间")
    return value


def _validate_args(tool_name: str, args) -> dict:
    """按工具校验参数，返回归一化参数 dict（带默认值）。"""
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise InvalidParamsError(
            f"arguments 须为对象，收到 {type(args).__name__}")
    schema = next(t["inputSchema"] for t in TOOLS if t["name"] == tool_name)
    unknown = sorted(set(args) - set(schema["properties"]))
    if unknown:
        raise InvalidParamsError(f"未知参数：{', '.join(unknown)}")

    if tool_name in ("bilibili_search", "youtube_search"):
        return {"query": _require_str(args, "query"), "n": _optional_n(args)}
    if tool_name == "youtube_subs":
        lang = args.get("lang", "en")
        if not isinstance(lang, str) or not _LANG_RE.match(lang.strip()):
            raise InvalidParamsError("参数 lang 须为语言代码，如 en、zh-Hans")
        return {"url": _require_str(args, "url"), "lang": lang.strip()}
    if tool_name == "rss":
        return {"url": _require_str(args, "url"), "n": _optional_n(args)}
    if tool_name == "web":
        return {"url": _require_str(args, "url")}
    if tool_name == "doctor":
        offline = args.get("offline", False)
        if not isinstance(offline, bool):
            raise InvalidParamsError(
                f"参数 offline 须为布尔值，收到 {type(offline).__name__}")
        return {"offline": offline}
    raise InvalidParamsError(f"未知工具 {tool_name}")  # pragma: no cover


class McpServer:
    """MCP 协议处理核心。config/resilience 可注入（测试隔离用）。

    渠道调用与 CLI 完全同路：channel_config -> run_channel(限频/熔断/缓存)
    -> 渠道函数。渠道名与 CLI 子命令一致，缓存与熔断状态两边共享。
    """

    def __init__(self, config: dict | None = None,
                 resilience: Resilience | None = None):
        self.config = config if config is not None else load_config()
        self.resilience = resilience if resilience is not None else Resilience()

    # -- 工具执行 ---------------------------------------------------------

    def _run(self, channel: str, fetch_args: dict, fetch) -> dict:
        cfg = channel_config(self.config, channel)
        return run_channel(channel, fetch_args, cfg, self.resilience,
                           lambda: fetch(cfg))

    def call_tool(self, name: str, args: dict) -> dict:
        """执行工具，返回渠道结果 dict（ok 字段表成败）。"""
        if name == "bilibili_search":
            return self._run("bilibili-search", args,
                             lambda cfg: bilibili.search(args["query"], args["n"], cfg))
        if name == "youtube_search":
            return self._run("youtube-search", args,
                             lambda cfg: youtube.search(args["query"], args["n"], cfg))
        if name == "youtube_subs":
            return self._run("youtube-subs", args,
                             lambda cfg: youtube.subtitles(args["url"], args["lang"], cfg))
        if name == "rss":
            return self._run("rss", args,
                             lambda cfg: feeds.rss(args["url"], args["n"], cfg))
        if name == "web":
            return self._run("web", args,
                             lambda cfg: feeds.web(args["url"], cfg))
        if name == "doctor":
            result = run_doctor(self.config, offline=args["offline"])
            # doctor 报告无 ok 字段：补一个总判（offline 时只查环境，视为 ok）
            if "ok" not in result:
                channels = result.get("channels", {})
                checked = [c for c in channels.values() if c.get("checked")]
                result = {**result,
                          "ok": all(c.get("ok") for c in checked) if checked else True}
            return result
        raise InvalidParamsError(f"未知工具 {name}")  # pragma: no cover

    # -- JSON-RPC 分发 ----------------------------------------------------

    def handle(self, message) -> dict | None:
        """处理一条已解析的 JSON-RPC 消息；通知返回 None（无响应）。"""
        if not isinstance(message, dict):
            return self._error(None, INVALID_REQUEST,
                               "请求须为 JSON 对象（不支持批量数组）")
        is_notification = "id" not in message
        msg_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return self._error(msg_id, INVALID_REQUEST, "缺少 method")
        params = message.get("params")
        if params is not None and not isinstance(params, dict):
            if is_notification:
                return None
            return self._error(msg_id, INVALID_PARAMS, "params 须为对象")

        try:
            result = self._dispatch(method, params or {}, is_notification)
        except InvalidParamsError as exc:
            if is_notification:
                return None
            return self._error(msg_id, INVALID_PARAMS, str(exc))
        except _MethodNotFound:
            if is_notification:
                return None
            return self._error(msg_id, METHOD_NOT_FOUND, f"未知方法 {method}")
        except Exception as exc:  # 兜底：单条消息失败绝不拖垮 server
            print(f"zero-login-reach mcp: 处理 {method} 失败："
                  f"{type(exc).__name__}: {exc}", file=sys.stderr)
            if is_notification:
                return None
            return self._error(msg_id, INTERNAL_ERROR,
                               f"{type(exc).__name__}: {exc}")
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: dict, is_notification: bool):
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = (requested if requested in SUPPORTED_PROTOCOL_VERSIONS
                       else LATEST_PROTOCOL_VERSION)
            return {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": _INSTRUCTIONS,
            }
        if method in ("notifications/initialized", "notifications/cancelled"):
            return None  # 通知，无响应
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._tools_call(params)
        raise _MethodNotFound(method)

    def _tools_call(self, params: dict) -> dict:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise InvalidParamsError("缺少必填参数 name（工具名）")
        if name not in _TOOL_NAMES:
            raise InvalidParamsError(
                f"未知工具 {name}，可用：{', '.join(sorted(_TOOL_NAMES))}")
        args = _validate_args(name, params.get("arguments"))
        result = self.call_tool(name, args)
        return {
            "content": [{
                "type": "text",
                "text": json.dumps(result, ensure_ascii=False),
            }],
            "structuredContent": result,
            "isError": not result.get("ok", True),
        }

    @staticmethod
    def _error(msg_id, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": code, "message": message}}


class _MethodNotFound(Exception):
    pass


def serve(stdin=None, stdout=None, server: McpServer | None = None) -> int:
    """stdio 主循环：一行一条 JSON-RPC 消息，直到 EOF。返回退出码 0。"""
    force_utf8_stdio()  # Windows cp1252 下中文协议 JSON 会写崩，先强制 UTF-8
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    server = server if server is not None else McpServer()
    print(f"zero-login-reach mcp server v{__version__} 已启动（stdio，零登录）",
          file=sys.stderr)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            response = McpServer._error(None, PARSE_ERROR, f"JSON 解析失败：{exc}")
        else:
            response = server.handle(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def serve_stdio() -> int:
    """CLI 入口：配置缺失等启动失败走 stderr + 非零退出码，不污染 stdout。"""
    try:
        server = McpServer()
    except Exception as exc:
        print(f"zero-login-reach mcp 启动失败：{type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1
    try:
        return serve(server=server)
    except KeyboardInterrupt:
        return 0

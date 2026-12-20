"""MCP server 离线测试：mock 渠道，不打真实平台。

运行：python -m unittest tests.test_mcp（或 discover tests）
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zero_login_reach import mcp_server
from zero_login_reach.cli import build_parser
from zero_login_reach.config import load_config
from zero_login_reach.mcp_server import McpServer, serve
from zero_login_reach.resilience import Resilience

CONFIG = load_config(ROOT / "channels.json")

OK_RESULT = {"channel": "fake", "ok": True, "items": [{"title": "示例"}]}


def make_server() -> McpServer:
    tmp = tempfile.mkdtemp()
    resilience = Resilience(Path(tmp), clock=lambda: 1000.0,
                            sleep=lambda seconds: None)
    return McpServer(config=CONFIG, resilience=resilience)


def rpc(server, method, params=None, msg_id=1):
    message = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        message["params"] = params
    return server.handle(message)


def call_tool(server, name, arguments=None, msg_id=1):
    params = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return rpc(server, "tools/call", params, msg_id)


class TestInitializeAndDiscovery(unittest.TestCase):
    def setUp(self):
        self.server = make_server()

    def test_initialize_echoes_supported_version(self):
        resp = rpc(self.server, "initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        })
        result = resp["result"]
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertEqual(result["serverInfo"]["name"], "zero-login-reach")
        self.assertIn("tools", result["capabilities"])

    def test_initialize_unknown_version_returns_latest(self):
        resp = rpc(self.server, "initialize", {"protocolVersion": "1999-01-01"})
        self.assertEqual(resp["result"]["protocolVersion"],
                         mcp_server.LATEST_PROTOCOL_VERSION)

    def test_initialized_notification_no_response(self):
        self.assertIsNone(self.server.handle(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        # 未知通知同样无响应、不崩溃
        self.assertIsNone(self.server.handle(
            {"jsonrpc": "2.0", "method": "notifications/whatever"}))

    def test_ping(self):
        self.assertEqual(rpc(self.server, "ping")["result"], {})

    def test_tools_list_complete_schemas(self):
        tools = rpc(self.server, "tools/list")["result"]["tools"]
        self.assertEqual(
            [t["name"] for t in tools],
            ["bilibili_search", "youtube_search", "youtube_subs",
             "rss", "web", "doctor"])
        for tool in tools:
            schema = tool["inputSchema"]
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            for required in schema["required"]:
                self.assertIn(required, schema["properties"])
        by_name = {t["name"]: t for t in tools}
        self.assertEqual(by_name["bilibili_search"]["inputSchema"]["required"],
                         ["query"])
        n_schema = by_name["rss"]["inputSchema"]["properties"]["n"]
        self.assertEqual((n_schema["minimum"], n_schema["maximum"]), (1, 100))
        self.assertEqual(by_name["doctor"]["inputSchema"]["required"], [])

    def test_unknown_method_error(self):
        resp = rpc(self.server, "resources/list")
        self.assertEqual(resp["error"]["code"], mcp_server.METHOD_NOT_FOUND)
        self.assertEqual(resp["id"], 1)

    def test_invalid_message_shapes(self):
        self.assertEqual(self.server.handle([{"jsonrpc": "2.0"}])["error"]["code"],
                         mcp_server.INVALID_REQUEST)
        self.assertEqual(rpc(self.server, "")["error"]["code"],
                         mcp_server.INVALID_REQUEST)
        resp = self.server.handle({"jsonrpc": "2.0", "id": 9,
                                   "method": "ping", "params": [1]})
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS)


class TestToolsCall(unittest.TestCase):
    def setUp(self):
        self.server = make_server()

    def assert_tool_ok(self, resp):
        result = resp["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"], OK_RESULT)
        self.assertEqual(json.loads(result["content"][0]["text"]), OK_RESULT)
        self.assertEqual(result["content"][0]["type"], "text")

    def test_bilibili_search(self):
        with mock.patch.object(mcp_server.bilibili, "search",
                               return_value=dict(OK_RESULT)) as fake:
            resp = call_tool(self.server, "bilibili_search",
                             {"query": "光遇", "n": 3})
        self.assert_tool_ok(resp)
        self.assertEqual(fake.call_args.args[:2], ("光遇", 3))

    def test_youtube_search_default_n(self):
        with mock.patch.object(mcp_server.youtube, "search",
                               return_value=dict(OK_RESULT)) as fake:
            resp = call_tool(self.server, "youtube_search", {"query": "Sky"})
        self.assert_tool_ok(resp)
        self.assertEqual(fake.call_args.args[:2], ("Sky", 5))

    def test_youtube_subs_default_lang(self):
        with mock.patch.object(mcp_server.youtube, "subtitles",
                               return_value=dict(OK_RESULT)) as fake:
            resp = call_tool(self.server, "youtube_subs",
                             {"url": "https://www.youtube.com/watch?v=x"})
        self.assert_tool_ok(resp)
        self.assertEqual(fake.call_args.args[1], "en")

    def test_rss_and_web(self):
        with mock.patch.object(mcp_server.feeds, "rss",
                               return_value=dict(OK_RESULT)):
            self.assert_tool_ok(call_tool(
                self.server, "rss",
                {"url": "https://example.com/feed.xml", "n": 2}))
        with mock.patch.object(mcp_server.feeds, "web",
                               return_value=dict(OK_RESULT)):
            self.assert_tool_ok(call_tool(
                self.server, "web", {"url": "https://example.com/"}))

    def test_doctor_offline(self):
        resp = call_tool(self.server, "doctor", {"offline": True})
        result = resp["result"]
        self.assertFalse(result["isError"])
        self.assertIn("environment", result["structuredContent"])
        self.assertTrue(result["structuredContent"]["ok"])

    def test_doctor_no_arguments(self):
        # offline 省略时默认 False 会打平台探针；这里 mock 掉 run_doctor 验证默认传递
        with mock.patch.object(mcp_server, "run_doctor",
                               return_value={"channels": {}}) as fake:
            resp = call_tool(self.server, "doctor")
        fake.assert_called_once_with(CONFIG, offline=False)
        self.assertFalse(resp["result"]["isError"])

    def test_channel_failure_is_tool_error_not_rpc_error(self):
        failure = {"channel": "bilibili-search", "ok": False, "error": "412 风控"}
        with mock.patch.object(mcp_server.bilibili, "search",
                               return_value=failure):
            resp = call_tool(self.server, "bilibili_search", {"query": "x"})
        self.assertNotIn("error", resp)
        self.assertTrue(resp["result"]["isError"])
        self.assertEqual(resp["result"]["structuredContent"], failure)

    def test_unknown_tool(self):
        resp = call_tool(self.server, "parallel_search", {"query": "x"})
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS)
        self.assertIn("未知工具", resp["error"]["message"])

    def test_missing_tool_name(self):
        resp = rpc(self.server, "tools/call", {"arguments": {}})
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS)


class TestParamValidation(unittest.TestCase):
    def setUp(self):
        self.server = make_server()

    def assert_invalid(self, name, arguments):
        resp = call_tool(self.server, name, arguments)
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS,
                         msg=f"{name} {arguments} -> {resp}")

    def test_missing_and_empty_required(self):
        self.assert_invalid("bilibili_search", {})
        self.assert_invalid("bilibili_search", {"query": "  "})
        self.assert_invalid("rss", {"n": 3})
        self.assert_invalid("web", {"url": None})

    def test_wrong_types(self):
        self.assert_invalid("bilibili_search", {"query": 123})
        self.assert_invalid("bilibili_search", {"query": "x", "n": "5"})
        self.assert_invalid("bilibili_search", {"query": "x", "n": True})
        self.assert_invalid("bilibili_search", {"query": "x", "n": 2.5})
        self.assert_invalid("doctor", {"offline": "yes"})
        self.assert_invalid("youtube_subs",
                            {"url": "https://youtu.be/x", "lang": "en; rm"})

    def test_n_range(self):
        self.assert_invalid("rss", {"url": "https://e.com/f", "n": 0})
        self.assert_invalid("rss", {"url": "https://e.com/f", "n": 101})
        with mock.patch.object(mcp_server.feeds, "rss",
                               return_value=dict(OK_RESULT)):
            for n in (1, 100):
                resp = call_tool(self.server, "rss",
                                 {"url": f"https://e.com/{n}", "n": n})
                self.assertFalse(resp["result"]["isError"])

    def test_unknown_argument_rejected(self):
        self.assert_invalid("web", {"url": "https://e.com/", "cookie": "x"})

    def test_arguments_not_object(self):
        resp = rpc(self.server, "tools/call",
                   {"name": "web", "arguments": "https://e.com/"})
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS)


class TestStdioLoop(unittest.TestCase):
    def test_serve_stdout_only_protocol_json(self):
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            "",  # 空行跳过
            "this is not json",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
        ]
        stdout = io.StringIO()
        code = serve(stdin=io.StringIO("\n".join(lines) + "\n"),
                     stdout=stdout, server=make_server())
        self.assertEqual(code, 0)
        responses = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in responses], [1, None, 2, 3])
        self.assertEqual(responses[1]["error"]["code"], mcp_server.PARSE_ERROR)
        self.assertEqual(len(responses[3]["result"]["tools"]), 6)

    def test_cli_parser_has_mcp_subcommand(self):
        self.assertEqual(build_parser().parse_args(["mcp"]).cmd, "mcp")

    def test_module_entrypoint_subprocess(self):
        """python -m zero_login_reach mcp 端到端冒烟（只握手+列工具，不打平台）。"""
        # PYTHONIOENCODING=cp1252 模拟 Windows 默认编码：中文协议 JSON 不能写崩
        env = {**os.environ, "ZLR_STATE_DIR": tempfile.mkdtemp(),
               "PYTHONIOENCODING": "cp1252"}
        requests = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05",
                                   "capabilities": {},
                                   "clientInfo": {"name": "t", "version": "0"}}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        ]) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "zero_login_reach", "mcp"],
            input=requests, capture_output=True, text=True, encoding="utf-8",
            cwd=ROOT, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [1, 2])
        self.assertEqual(len(responses[1]["result"]["tools"]), 6)


if __name__ == "__main__":
    unittest.main()

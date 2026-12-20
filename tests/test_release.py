"""发布相关离线测试：channels.json schema 校验 + yt-dlp 环境隔离。

运行：python -m unittest discover tests（与 test_offline.py 一起）
全部离线，不打真实平台、不真跑 yt-dlp。
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero_login_reach.channels import youtube
from zero_login_reach.config import ConfigError, load_config, validate_config

ROOT = Path(__file__).resolve().parent.parent
GOOD = json.loads((ROOT / "channels.json").read_text(encoding="utf-8"))


def mutated(mutator):
    config = copy.deepcopy(GOOD)
    mutator(config)
    return config


class TestSchemaGood(unittest.TestCase):
    def test_shipped_config_valid_both_copies(self):
        # 根目录与包内两份 channels.json 都必须过校验（同步机制不破）
        load_config(ROOT / "channels.json")
        load_config(ROOT / "zero_login_reach" / "channels.json")

    def test_minimal_config_valid(self):
        validate_config({"channels": {"rss": {}}})

    def test_comment_fields_allowed_anywhere(self):
        config = mutated(lambda c: c["channels"]["rss"].update(_note="随便写"))
        validate_config(config)

    def test_load_config_bad_file_human_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "channels.json"
            bad.write_text(json.dumps({"channels": {"web": {"timeout_seconds": -1}}}),
                           encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                load_config(bad)
            self.assertIn("channels.web.timeout_seconds", str(ctx.exception))


class TestSchemaBad(unittest.TestCase):
    def assert_bad(self, config, *needles):
        with self.assertRaises(ConfigError) as ctx:
            validate_config(config)
        message = str(ctx.exception)
        for needle in needles:
            self.assertIn(needle, message)

    def test_top_level_not_object(self):
        self.assert_bad([1, 2], "顶层")

    def test_missing_channels(self):
        self.assert_bad({"version": 1}, "channels")

    def test_unknown_field_typo(self):
        config = mutated(lambda c: c["defaults"].update(timout_seconds=5))
        self.assert_bad(config, "defaults.timout_seconds", "拼写")

    def test_wrong_types(self):
        config = mutated(lambda c: c["channels"]["web"].update(timeout_seconds="快"))
        self.assert_bad(config, "channels.web.timeout_seconds", "字符串")
        config = mutated(lambda c: c["defaults"].update(max_redirects=True))
        self.assert_bad(config, "defaults.max_redirects", "布尔")
        config = mutated(lambda c: c["defaults"]["cache"].update(ttl_seconds=None))
        self.assert_bad(config, "defaults.cache.ttl_seconds")

    def test_out_of_range(self):
        config = mutated(lambda c: c["channels"]["rss"].update(timeout_seconds=0))
        self.assert_bad(config, "channels.rss.timeout_seconds", "大于 0")
        config = mutated(lambda c: c["defaults"].update(max_response_bytes=10**12))
        self.assert_bad(config, "defaults.max_response_bytes", "之间")
        config = mutated(
            lambda c: c["defaults"]["circuit_breaker"].update(failure_threshold=0))
        self.assert_bad(config, "failure_threshold")

    def test_nan_rejected(self):
        config = mutated(lambda c: c["defaults"].update(timeout_seconds=float("nan")))
        self.assert_bad(config, "timeout_seconds", "有限")

    def test_cookie_header_forbidden(self):
        config = mutated(
            lambda c: c["channels"]["bilibili-search"]["headers"].update(
                Cookie="SESSDATA=secret"))
        self.assert_bad(config, "Cookie", "零登录")
        config = mutated(
            lambda c: c["channels"]["rss"].update(
                headers={"authorization": "Bearer x"}))
        self.assert_bad(config, "零登录")

    def test_header_injection_rejected(self):
        config = mutated(
            lambda c: c["channels"]["rss"].update(
                headers={"Referer": "https://x/\r\nInjected: 1"}))
        self.assert_bad(config, "headers.Referer")

    def test_bad_endpoint(self):
        def break_url(c):
            c["channels"]["bilibili-search"]["endpoints"][0]["url"] = "file:///etc/passwd"
        self.assert_bad(mutated(break_url), "endpoints[0].url", "http")
        def cred_url(c):
            c["channels"]["bilibili-search"]["endpoints"][0]["url"] = \
                "https://user:pass@api.example.com/"
        self.assert_bad(mutated(cred_url), "账号密码")
        config = mutated(lambda c: c["channels"]["rss"].update(endpoints=[]))
        self.assert_bad(config, "endpoints", "非空")

    def test_retry_overlap_and_inverted_delays(self):
        config = mutated(
            lambda c: c["defaults"]["retry"]["no_retry_statuses"].append(429))
        self.assert_bad(config, "429", "retry_statuses")
        config = mutated(
            lambda c: c["defaults"]["retry"].update(base_delay_seconds=50.0))
        self.assert_bad(config, "base_delay_seconds")

    def test_bad_status_code(self):
        config = mutated(
            lambda c: c["defaults"]["retry"].update(retry_statuses=[999]))
        self.assert_bad(config, "retry_statuses", "100 到 599")

    def test_future_version(self):
        config = mutated(lambda c: c.update(version=99))
        self.assert_bad(config, "version", "升级")

    def test_bad_channel_name(self):
        self.assert_bad({"channels": {"Bad Name": {}}}, "渠道名")

    def test_all_errors_listed_at_once(self):
        def break_two(c):
            c["defaults"]["timeout_seconds"] = -5
            c["channels"]["web"]["max_redirects"] = "多"
        with self.assertRaises(ConfigError) as ctx:
            validate_config(mutated(break_two))
        message = str(ctx.exception)
        self.assertIn("defaults.timeout_seconds", message)
        self.assertIn("channels.web.max_redirects", message)
        self.assertIn("共 2 处", message)


class TestYtdlpEnvIsolation(unittest.TestCase):
    BASE = {
        "PATH": "/usr/bin",
        "HOME": "/home/someone",
        "XDG_CONFIG_HOME": "/home/someone/.config",
        "YTDLP_COOKIES": "/home/someone/cookies.txt",
        "YTDLP_CONFIG": "/home/someone/yt-dlp.conf",
        "SOME_COOKIE_JAR": "secret",
        "NETRC": "/home/someone/.netrc",
        "PYTHONPATH": "/tmp/evil",
        "NODE_OPTIONS": "--require /tmp/evil.js",
        "http_proxy": "http://127.0.0.1:7890",
        "HTTPS_PROXY": "http://127.0.0.1:7890",
        "SSL_CERT_FILE": "/etc/ssl/certs/ca.pem",
        "LANG": "zh_CN.UTF-8",
    }

    def test_login_and_injection_vars_stripped(self):
        env = youtube.build_ytdlp_env(base=dict(self.BASE), home="/tmp/isolated")
        for gone in ("YTDLP_COOKIES", "YTDLP_CONFIG", "SOME_COOKIE_JAR",
                     "NETRC", "PYTHONPATH", "NODE_OPTIONS"):
            self.assertNotIn(gone, env)

    def test_proxy_ca_and_path_preserved(self):
        # 代理与证书校验相关变量必须原样保留，不破坏现有行为
        env = youtube.build_ytdlp_env(base=dict(self.BASE), home="/tmp/isolated")
        self.assertEqual(env["http_proxy"], self.BASE["http_proxy"])
        self.assertEqual(env["HTTPS_PROXY"], self.BASE["HTTPS_PROXY"])
        self.assertEqual(env["SSL_CERT_FILE"], self.BASE["SSL_CERT_FILE"])
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["LANG"], "zh_CN.UTF-8")

    def test_home_and_xdg_redirected(self):
        env = youtube.build_ytdlp_env(base=dict(self.BASE), home="/tmp/isolated")
        # 路径分隔符随平台（Windows 是反斜杠），用 Path 比较不写死字符串
        home = Path("/tmp/isolated")
        self.assertEqual(Path(env["HOME"]), home)
        self.assertEqual(Path(env["XDG_CONFIG_HOME"]), home / "config")
        self.assertEqual(Path(env["XDG_CACHE_HOME"]), home / "cache")
        self.assertEqual(Path(env["USERPROFILE"]), home)
        self.assertEqual(Path(env["APPDATA"]), home / "config")
        self.assertNotIn("/home/someone", json.dumps(env))

    def test_run_ytdlp_uses_temp_home_and_cleans_up(self):
        seen = {}

        class Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_runner(cmd, capture_output, text, timeout, env, **_kwargs):
            seen["cmd"] = cmd
            seen["env"] = env
            seen["home_exists_during"] = Path(env["HOME"]).is_dir()
            seen["config_exists_during"] = Path(env["XDG_CONFIG_HOME"]).is_dir()
            return Proc()

        with mock.patch.object(youtube, "find_ytdlp", return_value="yt-dlp"):
            youtube._run_ytdlp(["--", "https://www.youtube.com/watch?v=x"],
                               timeout=5, runner=fake_runner)
        self.assertIn("--ignore-config", seen["cmd"])
        self.assertEqual(seen["cmd"][-2:], ["--", "https://www.youtube.com/watch?v=x"])
        self.assertTrue(seen["home_exists_during"])
        self.assertTrue(seen["config_exists_during"])
        # 临时目录用完即删，不留痕迹
        self.assertFalse(Path(seen["env"]["HOME"]).exists())
        self.assertNotEqual(seen["env"]["HOME"], str(Path.home()))

    def test_search_still_validates_and_separates_args(self):
        seen = {}

        class Proc:
            returncode = 0
            stdout = '{"title": "t", "id": "1", "channel": "c", "url": "u"}\n'
            stderr = ""

        def fake_runner(cmd, capture_output, text, timeout, env, **_kwargs):
            seen["cmd"] = cmd
            return Proc()

        with mock.patch.object(youtube, "find_ytdlp", return_value="yt-dlp"):
            result = youtube.search("--exec=echo pwned", 3, {}, runner=fake_runner)
        self.assertTrue(result["ok"])
        # 搜索词在 -- 之后，只会被当搜索词，不会被当选项
        self.assertEqual(seen["cmd"][-2], "--")
        self.assertTrue(seen["cmd"][-1].startswith("ytsearch3:"))


if __name__ == "__main__":
    unittest.main()

"""离线测试：全部 mock，不打真实平台。运行：python -m unittest discover tests"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero_login_reach.channels import bilibili, feeds, youtube
from zero_login_reach.channels.base import run_channel
from zero_login_reach.config import channel_config, load_config
from zero_login_reach.http import HttpResult, backoff_delay, http_get
from zero_login_reach.resilience import Resilience
from zero_login_reach.safety import UnsafeUrlError, assert_public_url

CONFIG = load_config(Path(__file__).resolve().parent.parent / "channels.json")


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make_resilience(clock):
    tmp = tempfile.mkdtemp()
    return Resilience(Path(tmp), clock=clock.time, sleep=clock.sleep)


class TestConfig(unittest.TestCase):
    def test_channel_merge(self):
        cfg = channel_config(CONFIG, "bilibili-search")
        self.assertEqual(cfg["timeout_seconds"], 20)  # 来自 defaults
        self.assertEqual(cfg["rate_limit"]["min_interval_seconds"], 3.0)  # 渠道覆盖
        self.assertEqual(len(cfg["endpoints"]), 2)


class TestSafety(unittest.TestCase):
    def test_blocks_private_and_metadata(self):
        for url in [
            "http://127.0.0.1/admin",
            "http://10.0.0.5/",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/",
            "file:///etc/passwd",
            "http://localhost:8080/",
            "http://printer.local/",
        ]:
            with self.assertRaises(UnsafeUrlError, msg=url):
                assert_public_url(url)

    def test_blocks_domain_resolving_to_private(self):
        with self.assertRaises(UnsafeUrlError):
            assert_public_url("https://evil.example.com/", resolver=lambda h: ["10.1.2.3"])

    def test_allows_fake_ip_proxy_range(self):
        # 198.18.0.0/15 fake-ip 占位解析放行（代理按域名转发）
        self.assertEqual(
            assert_public_url("https://api.example.com/", resolver=lambda h: ["198.18.1.2"]),
            "https://api.example.com/",
        )

    def test_allows_public(self):
        self.assertEqual(
            assert_public_url("https://example.com/", resolver=lambda h: ["93.184.216.34"]),
            "https://example.com/",
        )


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def iter_content(self, chunk_size=65536):
        yield self._body

    def close(self):
        pass


class FakeSession:
    """按 URL 顺序返回预设响应，记录请求。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def get(self, url, **kwargs):
        self.requests.append(url)
        return self.responses.pop(0)


CFG = channel_config(CONFIG, "web")


class TestHttp(unittest.TestCase):
    def test_redirect_to_private_blocked(self):
        session = FakeSession([
            FakeResponse(302, headers={"Location": "http://169.254.169.254/"}),
        ])
        with self.assertRaises(UnsafeUrlError):
            http_get("https://93.184.216.34/", CFG, session=session, sleep=lambda s: None)

    def test_412_no_retry(self):
        session = FakeSession([FakeResponse(412)])
        result = http_get("https://93.184.216.34/", CFG, session=session,
                          sleep=lambda s: None)
        self.assertEqual(result.status, 412)
        self.assertEqual(len(session.requests), 1)  # 风控不重试

    def test_429_retries_with_backoff(self):
        slept = []
        session = FakeSession([
            FakeResponse(429, headers={"Retry-After": "2"}),
            FakeResponse(200, b"ok"),
        ])
        result = http_get("https://93.184.216.34/", CFG, session=session,
                          sleep=slept.append)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(slept, [2.0])  # 听 Retry-After

    def test_size_limit(self):
        cfg = dict(CFG, max_response_bytes=10)
        session = FakeSession([FakeResponse(200, b"x" * 100)])
        with self.assertRaises(ValueError):
            http_get("https://93.184.216.34/", cfg, session=session, sleep=lambda s: None)

    def test_backoff_grows_and_caps(self):
        import random
        rng = random.Random(42)
        delays = [backoff_delay(i, CFG, rng=rng) for i in range(6)]
        self.assertLess(delays[0], delays[3])
        self.assertLessEqual(max(delays), 30.0 * 1.3)


class TestBilibiliFallback(unittest.TestCase):
    def test_fallback_to_second_endpoint(self):
        cfg = channel_config(CONFIG, "bilibili-search")
        calls = []

        def getter(url, cfg_, params=None, headers=None):
            calls.append(url)
            if "all/v2" in url:
                return HttpResult(412, b"", url)
            payload = {"code": 0, "data": {"result": [
                {"title": "标题<em>高亮</em>", "bvid": "BV1xx", "author": "作者", "play": 10}
            ]}}
            return HttpResult(200, json.dumps(payload).encode(), url)

        result = bilibili.search("Sky", 5, cfg, getter=getter)
        self.assertTrue(result["ok"])
        self.assertEqual(result["endpoint_used"], "search-type")
        self.assertEqual(result["results"][0]["title"], "标题高亮")
        self.assertEqual(len(calls), 2)

    def test_all_endpoints_fail_gives_diagnosis(self):
        cfg = channel_config(CONFIG, "bilibili-search")
        result = bilibili.search(
            "Sky", 5, cfg, getter=lambda url, c, params=None, headers=None: HttpResult(412, b"", url)
        )
        self.assertFalse(result["ok"])
        self.assertIn("IP 风控", result["error"])


class TestResilience(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.resilience = make_resilience(self.clock)
        self.cfg = channel_config(CONFIG, "rss")

    def test_cache_hit_skips_fetch(self):
        calls = []

        def fetch():
            calls.append(1)
            return {"channel": "rss", "ok": True, "results": []}

        first = run_channel("rss", {"url": "https://example.com/f"}, self.cfg,
                            self.resilience, fetch)
        second = run_channel("rss", {"url": "https://example.com/f"}, self.cfg,
                             self.resilience, fetch)
        self.assertEqual(len(calls), 1)
        self.assertTrue(second.get("cached"))
        self.assertFalse(first.get("cached", False))

    def test_circuit_breaker_opens_and_recovers(self):
        def fetch():
            return {"channel": "rss", "ok": False, "error": "boom"}

        for _ in range(3):
            run_channel("rss", {"url": "u"}, self.cfg, self.resilience, fetch,
                        use_cache=False)
        blocked = run_channel("rss", {"url": "u"}, self.cfg, self.resilience, fetch,
                              use_cache=False)
        self.assertTrue(blocked.get("circuit_open"))
        self.clock.now += 601  # 冷却结束
        recovered = run_channel(
            "rss", {"url": "u"}, self.cfg, self.resilience,
            lambda: {"channel": "rss", "ok": True}, use_cache=False,
        )
        self.assertTrue(recovered["ok"])

    def test_rate_limit_waits(self):
        self.resilience.rate_limit_wait("rss", self.cfg)
        waited = self.resilience.rate_limit_wait("rss", self.cfg)
        self.assertGreater(waited, 0)
        self.assertTrue(self.clock.slept)

    def test_channel_isolation(self):
        def fetch_fail():
            raise RuntimeError("down")

        for _ in range(3):
            run_channel("rss", {"url": "u"}, self.cfg, self.resilience, fetch_fail,
                        use_cache=False)
        web_cfg = channel_config(CONFIG, "web")
        other = run_channel("web", {"url": "https://example.com"}, web_cfg,
                            self.resilience,
                            lambda: {"channel": "web", "ok": True}, use_cache=False)
        self.assertTrue(other["ok"])  # rss 熔断不影响 web


class TestParsing(unittest.TestCase):
    def test_rss_parse(self):
        xml = b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <title>Test Feed</title>
        <item><title>Item 1</title><link>https://example.com/1</link></item>
        </channel></rss>"""
        result = feeds.rss(
            "https://example.com/feed.xml", 5, CFG,
            getter=lambda url, c, **kw: HttpResult(200, xml, url),
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["feed_title"], "Test Feed")
        self.assertEqual(result["results"][0]["title"], "Item 1")

    def test_web_extract(self):
        html = b"<html><head><title>T</title></head><body><nav>menu</nav><p>hello world</p><script>x</script></body></html>"
        result = feeds.web(
            "https://example.com/", CFG,
            getter=lambda url, c, **kw: HttpResult(200, html, url),
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["title"], "T")
        self.assertIn("hello world", result["text_preview"])
        self.assertNotIn("menu", result["text_preview"])


class TestReviewFixes(unittest.TestCase):
    def test_blocks_cgnat_and_credentials(self):
        with self.assertRaises(UnsafeUrlError):
            assert_public_url("http://100.64.0.1/admin")
        with self.assertRaises(UnsafeUrlError):
            assert_public_url("https://user:pass@example.com/")

    def test_youtube_url_option_injection_blocked(self):
        result = youtube.subtitles("--exec=echo pwned", "en", {},
                                   runner=lambda *a, **k: 1 / 0)
        self.assertFalse(result["ok"])
        result = youtube.subtitles("--cookies-from-browser=chrome", "en", {},
                                   runner=lambda *a, **k: 1 / 0)
        self.assertFalse(result["ok"])

    def test_bilibili_business_code_error_not_normal(self):
        body = json.dumps({"code": -412, "message": "risk"}).encode()
        result = bilibili.search("x", 5, channel_config(CONFIG, "bilibili-search"),
                                 getter=lambda url, c, **kw: HttpResult(200, body, url))
        self.assertFalse(result["ok"])
        self.assertIn("-412", result["error"])

    def test_package_channels_json_in_sync(self):
        root = Path(__file__).resolve().parent.parent
        self.assertEqual((root / "channels.json").read_bytes(),
                         (root / "zero_login_reach" / "channels.json").read_bytes())


if __name__ == "__main__":
    unittest.main()

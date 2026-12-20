"""抗风控韧性（合规向）：限频、熔断、缓存、指数退避重试。

原则：被风控时停下等待而不是硬冲。不做验证码绕过、指纹伪装、换 IP。
状态持久化在 state_dir 的 JSON 文件里，跨进程生效。
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path

from .config import state_dir

_LOCK = threading.Lock()


class CircuitOpenError(RuntimeError):
    def __init__(self, channel: str, retry_after_seconds: float):
        self.channel = channel
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            f"渠道 {channel} 已熔断（连续失败），约 {retry_after_seconds:.0f} 秒后自动恢复；"
            "这段时间直接报错、不硬冲，避免风控加重。"
        )


class _JsonStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict:
        try:
            with self.path.open(encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, data: dict) -> None:
        # 临时名带 pid+线程 id：多进程同时写不互相踩（审查发现竞态）。
        tmp = self.path.with_name(
            f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)


class Resilience:
    """每渠道独立的限频 + 熔断 + 结果缓存。clock/sleep 可注入以便测试。"""

    def __init__(self, directory: Path | None = None, clock=time.time, sleep=time.sleep):
        directory = directory or state_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self._store = _JsonStore(directory / "state.json")
        self._lock_path = directory / "state.lock"
        self._clock = clock
        self._sleep = sleep

    @contextlib.contextmanager
    def _locked(self):
        """进程内锁 + 跨进程文件锁（O_EXCL 抢锁，超时/陈旧锁自动放弃，
        绝不因锁把工具卡死）。限频/熔断/缓存的读-改-写都在锁内。"""
        with _LOCK:
            fd = None
            deadline = time.time() + 2.0
            while time.time() < deadline:
                try:
                    fd = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    break
                except FileExistsError:
                    try:
                        if time.time() - self._lock_path.stat().st_mtime > 10:
                            self._lock_path.unlink()  # 陈旧锁（进程崩溃残留）
                            continue
                    except OSError:
                        pass
                    time.sleep(0.02)
                except OSError:
                    break
            try:
                yield
            finally:
                if fd is not None:
                    os.close(fd)
                    with contextlib.suppress(OSError):
                        self._lock_path.unlink()

    # ---------- 缓存 ----------
    @staticmethod
    def cache_key(channel: str, args: dict) -> str:
        raw = channel + "|" + json.dumps(args, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def cache_get(self, channel: str, args: dict, ttl_seconds: float):
        if ttl_seconds <= 0:
            return None
        with self._locked():
            entry = self._store.load().get("cache", {}).get(self.cache_key(channel, args))
        if entry and self._clock() - entry.get("at", 0) < ttl_seconds:
            return entry.get("value")
        return None

    def cache_put(self, channel: str, args: dict, value) -> None:
        # 单条结果过大不缓存，避免 state.json 被大响应撑爆。
        try:
            if len(json.dumps(value, ensure_ascii=False)) > 262144:
                return
        except (TypeError, ValueError):
            return
        with self._locked():
            data = self._store.load()
            cache = data.setdefault("cache", {})
            cache[self.cache_key(channel, args)] = {"at": self._clock(), "value": value}
            # 防止无限增长：只保留最近 200 条
            if len(cache) > 200:
                for key in sorted(cache, key=lambda k: cache[k].get("at", 0))[: len(cache) - 200]:
                    del cache[key]
            self._store.save(data)

    # ---------- 熔断 ----------
    def breaker_check(self, channel: str, cfg: dict) -> None:
        cooldown = cfg.get("circuit_breaker", {}).get("cooldown_seconds", 600)
        with self._locked():
            state = self._store.load().get("breaker", {}).get(channel, {})
        opened_at = state.get("opened_at")
        if opened_at:
            remaining = cooldown - (self._clock() - opened_at)
            if remaining > 0:
                raise CircuitOpenError(channel, remaining)

    def record_success(self, channel: str) -> None:
        with self._locked():
            data = self._store.load()
            data.setdefault("breaker", {})[channel] = {"failures": 0, "opened_at": None}
            self._store.save(data)

    def record_failure(self, channel: str, cfg: dict) -> None:
        threshold = cfg.get("circuit_breaker", {}).get("failure_threshold", 3)
        with self._locked():
            data = self._store.load()
            state = data.setdefault("breaker", {}).setdefault(
                channel, {"failures": 0, "opened_at": None}
            )
            state["failures"] = state.get("failures", 0) + 1
            if state["failures"] >= threshold:
                state["opened_at"] = self._clock()
            self._store.save(data)

    # ---------- 本地限频 ----------
    def rate_limit_wait(self, channel: str, cfg: dict) -> float:
        """保证同渠道两次请求间隔 >= min_interval，返回实际等待秒数。"""
        min_interval = cfg.get("rate_limit", {}).get("min_interval_seconds", 0)
        if min_interval <= 0:
            return 0.0
        with self._locked():
            data = self._store.load()
            last = data.setdefault("rate", {}).get(channel)
            now = self._clock()
            wait = 0.0
            if last is not None and now - last < min_interval:
                wait = min_interval - (now - last)
            data["rate"][channel] = now + wait
            self._store.save(data)
        if wait > 0:
            self._sleep(wait)
        return wait


def backoff_delay(attempt: int, cfg: dict, retry_after: float | None = None,
                  rng: random.Random | None = None) -> float:
    """指数退避 + 抖动；服务端给了 Retry-After 时优先听它的（有上限）。"""
    retry_cfg = cfg.get("retry", {})
    max_delay = retry_cfg.get("max_delay_seconds", 30.0)
    if retry_after is not None:
        return min(max(retry_after, 0.0), max_delay)
    base = retry_cfg.get("base_delay_seconds", 1.0)
    delay = min(base * (2 ** attempt), max_delay)
    jitter = (rng or random).uniform(0, delay * 0.3)
    return delay + jitter

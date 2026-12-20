"""渠道运行骨架：缓存 -> 熔断检查 -> 限频 -> 执行 -> 成功/失败记账。

每个渠道独立走这条流水线，互不影响（独立降级）。
"""
from __future__ import annotations

from ..resilience import CircuitOpenError, Resilience


def run_channel(name: str, args: dict, cfg: dict, resilience: Resilience,
                fetch, use_cache: bool = True) -> dict:
    ttl = cfg.get("cache", {}).get("ttl_seconds", 0)
    if use_cache:
        cached = resilience.cache_get(name, args, ttl)
        if cached is not None:
            return {**cached, "cached": True}
    try:
        resilience.breaker_check(name, cfg)
    except CircuitOpenError as exc:
        return {"channel": name, "ok": False, "circuit_open": True,
                "error": str(exc), "retry_after_seconds": exc.retry_after_seconds}
    resilience.rate_limit_wait(name, cfg)
    try:
        result = fetch()
    except Exception as exc:  # 渠道内任何失败都降级为结构化错误，不拖垮其他渠道
        resilience.record_failure(name, cfg)
        return {"channel": name, "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if result.get("ok"):
        resilience.record_success(name)
        if use_cache:
            resilience.cache_put(name, args, result)
    else:
        resilience.record_failure(name, cfg)
    return result

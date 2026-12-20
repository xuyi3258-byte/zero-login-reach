"""SSRF 防护：web/rss 抓取任意 URL 前的地址校验。

拦截：非 http(s) 协议、回环、私网、链路本地（含云元数据 169.254.169.254）、
保留/组播/未指定地址；域名解析出的每个 IP 都必须是公网地址；
重定向每一跳都重新校验（在 http 层手动跟随重定向实现）。

残余风险：DNS rebinding（校验后解析结果变化）无法在应用层完全消除，
见 README。固定平台接口（B站）同样走此校验。
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


class UnsafeUrlError(ValueError):
    """URL 指向内网/回环/元数据等不安全地址。"""


_FAKE_IP_RANGE = ipaddress.ip_network("198.18.0.0/15")


def _ip_is_public(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text)
    # 198.18.0.0/15 是基准测试保留段，实际被代理工具（Clash 等 fake-ip 模式）
    # 广泛用作域名占位解析，请求最终由代理按域名转发。拦它会让这类用户
    # 全部渠道失效；它非常规内网段，内网服务极少部署在此，故放行并在
    # README 写明取舍。真正的私网/回环/元数据地址照常拦截。
    if isinstance(ip, ipaddress.IPv4Address) and ip in _FAKE_IP_RANGE:
        return True
    # is_global 覆盖私网/回环/链路本地/保留/CGNAT(100.64.0.0/10)等全部
    # 非全球可路由段；只用 is_private 会漏掉 CGNAT（审查发现）。
    return ip.is_global


def resolve_host_ips(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def assert_public_url(url: str, resolver=resolve_host_ips) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"只允许 http/https，拒绝协议：{parsed.scheme or '(空)'}")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("拒绝带账号密码的 URL（避免凭据进缓存/日志）")
    host = parsed.hostname
    if not host:
        raise UnsafeUrlError("URL 缺少主机名")
    if host.lower() in ("localhost",) or host.lower().endswith(".local"):
        raise UnsafeUrlError(f"拒绝本地主机名：{host}")
    # 字面 IP 直接判断，不走 DNS
    try:
        ipaddress.ip_address(host)
    except ValueError:
        ips = resolver(host)
        if not ips:
            raise UnsafeUrlError(f"域名无法解析：{host}")
    else:
        ips = [host]
    for ip in ips:
        if not _ip_is_public(ip):
            raise UnsafeUrlError(f"拒绝非公网地址：{host} -> {ip}")
    return url

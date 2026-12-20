"""zero-login-reach: 零登录、只读、公开信息检索。

四渠道：B站搜索 / YouTube 搜索与字幕 / RSS / 网页正文。
设计原则：绝无 Cookie、登录、API key；渠道独立降级；规则参数与代码分离；
不做远程自动下发规则，不做验证码绕过/指纹伪装/换 IP 等对抗手段。
"""

__version__ = "0.2.1"


def force_utf8_stdio() -> None:
    """把 stdin/stdout/stderr 强制为 UTF-8。

    Windows 默认控制台/管道编码常是 cp1252 等区域编码，直接写中文
    JSON 会 UnicodeEncodeError 崩掉（MCP 协议与 CLI 输出都受影响）。
    MCP 协议与本工具输出一律 UTF-8。无 reconfigure 的流（如测试
    用的 StringIO）跳过；已关闭/不可重配的流忽略，不让它挡启动。
    """
    import sys

    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass

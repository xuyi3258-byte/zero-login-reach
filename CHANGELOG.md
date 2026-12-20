# CHANGELOG

本项目遵循语义化版本。规则参数（channels.json）变更会在此注明，
因为它可能改变渠道行为。升级前请先看这里——本工具不自动更新。

## 0.2.1 - 2026-12-20

- 修复 Windows 默认编码（cp1252）下 MCP/CLI 写中文 JSON 崩溃
  （UnicodeEncodeError）：入口强制 stdin/stdout/stderr 为 UTF-8，
  yt-dlp 子进程输出按 UTF-8 解码。规则参数未变。
- 修复 Windows 上一条路径分隔符写死的离线测试断言。

## 0.2.0 - 2026-12-20

首个公开发布版。

- 新增 MCP server 模式：可作为 MCP 工具接入支持 MCP 的 Agent，
  四渠道与 CLI 共用同一套限频/熔断/缓存与安全校验。
- README 双语（中文 / English），含与登录类全渠道工具的定位对比
  与零登录原则说明。
- channels.json schema 校验：结构/类型/取值范围/未知字段加载时
  校验，不合法用人话指出字段并拒绝运行；配置里禁止 Cookie /
  Authorization 请求头。现有合法配置不受影响，规则参数未变。
- yt-dlp 子进程环境隔离：HOME / XDG_* / APPDATA 指向一次性临时
  空目录，清除 YTDLP_*、带 COOKIE 的变量与 PYTHONPATH /
  NODE_OPTIONS 等注入通道；--ignore-config 与参数注入防护保留，
  代理与证书校验不受影响。
- 新增 SECURITY.md：零登录设计、安全边界、漏洞私下报告方式
  （GitHub Security Advisories）、非 root / 最小出口部署建议、
  不自动更新的原因。
- 新增发布相关离线测试（schema 校验好/坏配置、环境隔离构造）。

## 0.1.0 - 2026-12-20

首个本地打包版（未公开发布）。

- 四渠道：B站搜索（双公开接口有序回退）、YouTube 搜索/字幕（yt-dlp，
  强制 --ignore-config）、RSS、网页正文抽取。零登录、零 Cookie、零 API key。
- 抗风控韧性（合规向）：渠道独立降级、本地限频、指数退避+抖动、
  熔断冷却、结果缓存 TTL、412/429 人话诊断。
- 规则参数抽到 channels.json，与代码分离；不做远程自动下发。
- doctor 真实自检每渠道；update-check 只提醒不自动更新。
- 安全：SSRF 防护（含重定向逐跳复查）、响应大小上限。
- 跨平台 install.sh / install.ps1，只建项目内 .venv。
- 离线 mock 测试 22 项；CI 离线测试不打真实平台。
- 外部审查修复（发布前）：yt-dlp 参数注入拦截、SSRF 补 CGNAT 段与
  带凭据 URL 拒绝、跨进程状态文件锁、pip 安装打包 channels.json、
  B站业务码错误不再误报「正常」、doctor 走限频/熔断记账。

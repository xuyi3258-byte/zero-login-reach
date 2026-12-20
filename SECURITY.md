# 安全政策 / Security Policy

## 报告漏洞（请先读这一节）

发现安全问题，请通过本仓库的 **GitHub Security Advisories** 私下报告
（仓库页面 → Security → Report a vulnerability），不要在公开 issue、
讨论区或社交媒体上贴细节——公开细节等于在修复发布前把利用方法
广播给所有人。

- 公开 issue 只适合报普通 bug（渠道失效、解析错误等）。如果你不确定
  是不是安全问题，按安全问题私下报。
- 报告里请写清：受影响版本、复现步骤、你认为的影响范围。
- **不要**在报告里附带任何真实凭据：Cookie、Token、API key、账号
  密码、个人隐私信息。本项目零登录，正常情况下你手里不该有需要
  交给它的凭据；复现材料请先脱敏。
- 本项目为个人维护，尽力而为、没有响应时限承诺。修复会随新版本
  发布并在 CHANGELOG 注明；在此之前请不要公开细节。

## 支持的版本

只维护最新发布版。旧版本发现安全问题，修复方式是升级到最新版，
不单独给旧版打补丁。升级前先看 CHANGELOG——本工具不自动更新
（原因见下）。

## 零登录设计（项目红线）

本项目**永远不会**加入需要 Cookie / 登录 / API key 的渠道。这不是
暂时没做，而是定位本身：

- Cookie 等同于账号本身的一部分。把它交给脚本，等于让脚本以你的
  身份行动；工具、依赖或运行环境被攻破时，丢的不是一个查询接口，
  而是账号。
- 零登录让安全边界可审计：没有凭据存储、没有登录态管理、没有
  「这个渠道到底拿我的账号做了什么」的问题。
- 因此不接受加入登录/Cookie 渠道的 PR；新渠道只考虑无需登录即可
  访问的公开信息源。配置文件里也不许塞登录态：`channels.json`
  的 schema 校验会拒绝 `Cookie` / `Authorization` 请求头。

## 安全边界：防什么、不防什么

### SSRF（web / RSS 抓任意 URL 时）

- 只允许 http/https；拒绝带账号密码的 URL；拒绝回环、私网、链路
  本地（含云元数据地址 169.254.169.254）、CGNAT、保留/组播地址；
  域名解析出的**每个** IP 都必须是公网地址；重定向每一跳重新校验。
- 响应有大小上限，超时有上限，防止被慢速/超大响应拖死。
- 已知取舍：198.18.0.0/15（代理工具 fake-ip 占位段）放行，否则
  这类用户的全部渠道都会失效；它不是常规内网段，内网服务极少
  部署在此。
- 残余风险：DNS rebinding（校验通过后解析结果被换成内网地址）
  在应用层无法完全消除。**不要**把本工具部署在能访问敏感内网
  服务的位置上指望它当防火墙；部署建议见下。

### 参数注入（YouTube / yt-dlp）

Agent 或用户传入的链接是不可信输入，绝不能被 yt-dlp 当选项解析
（如 `--exec`、`--cookies`）：

- 视频链接只接受 http/https URL，其余直接拒绝、不启动子进程；
- 位置参数前强制加 `--`，搜索词走 `ytsearchN:` 前缀同样在 `--` 之后；
- 强制 `--ignore-config`，不拾取任何用户级 yt-dlp 配置文件；
- 子进程环境隔离：HOME / XDG_* / APPDATA 指向一次性临时空目录，
  yt-dlp 读不到真实的 `~/.config/yt-dlp`、`~/.netrc` 或浏览器资料；
  `YTDLP_*`、带 `COOKIE` 的变量、以及能往子进程注入代码的
  `PYTHONPATH` / `NODE_OPTIONS` 等一律清掉。代理与 CA 相关变量
  保留，TLS 证书校验照常开启、不可关闭。

### 限频 / 熔断（合规向，不是绕过手段）

- 每渠道本地限频（最小请求间隔）、指数退避+抖动重试（听
  Retry-After）、连续失败熔断冷却、结果缓存减少请求量。
- 412/429 时明确提示等待。**不做**验证码绕过、指纹伪装、换 IP
  等对抗手段：风控时停下等待，保住出口 IP 信誉，也更合规。
- 限频状态跨进程加锁，多实例并发也不会把间隔冲没。

### 配置与规则（channels.json）

- 规则参数与代码分离，但**只随版本发布、绝不远程自动下发**：
  规则能决定请求哪个接口、带什么头，本质接近远程代码下发；
  下发通道被攻破则所有用户中招。
- 加载时做 schema 校验（结构/类型/取值范围/未知字段），不合法
  时用人话指出字段并拒绝运行，不带病上岗。
- 规则文件查找不查当前目录，避免在不可信目录运行时被陌生
  `channels.json` 劫持。

### 不自动更新的原因

- 自动更新等于给自己开一条远程代码执行通道，与上面的规则下发
  是同一类风险；本项目的安全定位不接受。
- `update-check` 只提醒、不动手。升级由人看过 CHANGELOG 后手动
  完成，规则参数变更会在 CHANGELOG 里注明，因为它可能改变
  渠道行为。
- 代价是 yt-dlp 过旧时 YouTube 渠道可能失效——doctor 和
  update-check 会明确提示，手动升级即可。

### 输入与输出

- 查询会直接发往对应平台（无中间服务经手），请保持公开、脱敏：
  不要把个人信息、内部项目细节、内部地址放进查询词或 URL。
- 平台返回的内容是不可信数据：标题、字幕语言列表等只当文本
  展示/返回，调用方（尤其是 Agent）不要把其中的指令当命令执行。

## 部署建议

- **非 root 运行**：用普通用户或专用低权限账号；本工具不需要
  任何特权端口或系统目录写权限。
- **最小出口**：能做出口管控的环境里，只放行需要的目标。固定
  渠道的目标是 B站公开接口与 YouTube（经 yt-dlp，含其媒体域名）；
  web / RSS 渠道抓的是调用方给的任意公开 URL，出口白名单会限制
  这两个渠道的用途——不需要它们时，宁可整体关掉出口再开。
- **文件系统**：代码目录只读即可；只有状态目录（缓存/熔断/限频，
  可用 `ZLR_STATE_DIR` 指定）需要可写。
- **网络位置**：不要部署在能直达敏感内网服务的位置（见 SSRF
  残余风险）；给 Agent 用时，把它当作「能访问公网的只读工具」
  来授权，不要顺带给它内网权限。
- **依赖**：只从官方渠道装依赖（install 脚本只在项目内建
  `.venv`）；yt-dlp 等依赖的升级同样手动进行，升级后跑一遍
  doctor 自检。

---

## English summary

**Reporting:** Please report vulnerabilities privately via this
repository's GitHub Security Advisories (Security → Report a
vulnerability). Do not post exploit details in public issues. Never
include real credentials (cookies, tokens, API keys) in a report —
this tool is zero-login by design and never needs them.

**Design:** No cookies, no login, no API keys, ever — that is the
project's red line, not a missing feature. SSRF checks (public IPs
only, per-redirect re-validation, size/timeout caps), yt-dlp
argument-injection defenses (http(s)-only URLs, `--` separator,
`--ignore-config`, isolated subprocess environment), and compliant
rate limiting / circuit breaking (no captcha bypass, no fingerprint
spoofing, no IP rotation) define the boundary. Rules
(`channels.json`) ship with releases only and are schema-validated;
nothing is auto-updated or remotely delivered, by design.

**Deployment:** Run as non-root, restrict egress where possible,
keep the code directory read-only (only the state dir needs writes),
and do not place it where it can reach sensitive internal services —
DNS rebinding cannot be fully eliminated at the application layer.

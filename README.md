# zero-login-reach

[English](README.en.md) | 中文

零登录、只读、公开信息检索小工具：B站搜索 / YouTube 搜索与字幕 / RSS /
网页正文。给 AI Agent 和脚本当「眼睛」用，**不碰任何账号**。

## 先说前提（请先读完再决定用不用）

下面每一条都是这个工具的真实边界，先看清楚，免得用起来才发现
和想的不一样：

- **只有四个渠道**：B站搜索、YouTube 搜索/字幕、RSS、网页正文。
  就这四个，不多。
- **没有小红书 / X / Reddit，以后也不会加。** 那些平台要登录
  Cookie 才能看；本项目**永远不加需要登录/Cookie 的渠道**（理由见
  「零登录原则」）。想要这些平台的内容，请用别的工具，并自己
  评估把账号 Cookie 交给脚本的风险。
- **本项目不是 Agent Reach 的官方版、不是它的分支，和它没有任何
  隶属关系。** 只是定位相近时容易被拿来比较（见对比表），代码与
  维护彼此独立。
- **B站用的是公开但非官方的接口。** B站哪天改版，这个渠道可能
  直接下线，要等新版规则发布才能恢复；没人能保证它一直能用。
- **被平台风控时，工具救不了，只能等。** B站报 412、YouTube 报
  429，多数是你出口 IP 的信誉或请求频率问题，不是工具坏了，
  换规则也救不了。工具能做的只有停下等待、降低频率、冷却一段
  时间再试，不会硬冲、不会绕过。等多久能恢复由平台决定。
- **网页正文只抽静态 HTML。** 靠 JS 渲染才出内容的页面，拿不到
  全文，可能只有空壳或残缺文本。
- **YouTube 搜索/字幕依赖 yt-dlp，字幕还可能用到 Node。** yt-dlp
  过旧是该渠道失效的常见原因，需要你手动升级（update-check 会
  提醒）；Node 是可选依赖，缺失时字幕渠道可能降级，doctor 会
  明确报告。
- **需要 Python 3.10 或更高版本。** 支持 Windows / macOS / Linux。
- **不自动更新，也不远程下发规则。** 规则能决定工具去请求哪个
  接口、带什么请求头，远程下发本质上接近远程改你的工具；下发
  通道一旦被攻破，所有用户一起中招。所以规则只随版本发布，
  升级要你手动来，先看 CHANGELOG，update-check 只负责提醒。
- **仅供个人学习与研究。** 抓回来的内容版权归原作者；请遵守各
  平台的服务条款与当地法律，不要高频抓取，使用后果自负。
- **维护是尽力而为，不承诺时限。** 这是个人项目：渠道断了会尽量
  修，但不承诺多久修好，也不承诺每个渠道一直可用。
- **你的查询词会发往对应平台。** 搜什么，平台就收到什么。所以
  查询里不要带个人隐私、内部项目细节、内部地址等不能公开的
  信息。
- 工具会抓取你给的任意公开 URL，并已做内网地址拦截，但**不要
  把它暴露成可被他人调用的服务**；在内网机器上跑时，建议与
  内网服务隔离。

## 为什么存在 / 与登录类全渠道工具的区别

市面上有不少「给 Agent 接更多信息渠道」的工具，追求渠道尽可能全，
其中一部分渠道需要登录 Cookie 才能访问。本项目走另一条路：只做
**零登录版**——绝无 Cookie、登录、API key，代码小、能一眼审完，
渠道彼此独立降级。两种定位各有取舍，下表只陈述可核实的差异，
不评判高下，也不夸大本项目：

| 维度 | 本项目（zero-login-reach） | 登录类全渠道工具（一般情况） |
| --- | --- | --- |
| 渠道范围 | 只有 4 个公开渠道：B站搜索、YouTube 搜索/字幕、RSS、网页正文 | 渠道更多，可覆盖需登录才能看的平台（如 X / Reddit / 小红书等） |
| 是否需登录 / Cookie | 不需要，也不接受：无 Cookie、无登录、无 API key | 部分渠道需要把账号 Cookie 交给工具使用 |
| 封号风险 | 不碰账号，没有因交出 Cookie 导致的封号面；残余风险是出口 IP 被限流（412/429） | Cookie 被脚本使用可能触发平台风控，存在账号受限乃至封号的风险 |
| 数据与掌控方 | 本地运行，查询直接发往对应平台，无中间服务经手 | 取决于实现：本地工具同样直连；若走云端/托管服务，查询与凭据经手方更多 |
| 维护方式 | 规则随版本发布、手动升级，不远程下发规则；渠道独立降级，单点失效不全盘失效 | 渠道越多、登录态越复杂，平台改版与风控带来的维护面越大；部分工具靠远程更新规则保持可用 |

一句话：需要登录类平台内容时，请选全渠道工具并自行评估账号风险；
只需要公开信息、且不想把账号交给任何脚本时，用本项目。

## 零登录原则（项目红线）

**本项目永远不会加入需要 Cookie / 登录的渠道。** 这不是「暂时没做」，
而是定位本身：

- Cookie 等同于账号本身的一部分。把它交给脚本，就等于让脚本以你的
  身份行动；一旦工具、依赖或运行环境被攻破，丢的不是一个查询接口，
  而是账号。
- 登录类渠道的可用性系于平台风控：账号受限、Cookie 失效、验证弹窗
  都会让渠道突然断掉，且修复往往意味着更激进的对抗手段，与本项目
  「风控时停下等待」的合规向设计冲突。
- 零登录让安全边界可审计：没有凭据存储、没有登录态管理、没有
  「这个渠道到底拿我的账号做了什么」的问题，代码小到能一眼审完。

因此：不接受加入登录/Cookie 渠道的 PR（见维护政策）；新渠道只考虑
无需登录即可访问的公开信息源。

## 安装（照着做）

前提：已装 Python 3.10+（终端里 `python3 --version` 或
`python --version` 能看到版本号）。

1. 下载或克隆本项目，进入项目目录。
2. 运行安装脚本：
   - macOS / Linux：`bash install.sh`
   - Windows PowerShell：`.\install.ps1`
   （若之前装过，先删掉旧的 `.venv` 目录再运行，防依赖冲突。）
3. 脚本会在项目目录内建 `.venv` 并把依赖装进去，不写系统目录。
   依赖版本用兼容范围（requirements.txt），已实测版本在
   requirements.lock.txt。
4. 装完先体检（见「体检（doctor）」一节），确认四渠道状态再用。

**卸载**：删掉整个项目目录即可。工具不在系统目录留东西，也没有
账号数据需要清理；若在 Agent 客户端里配过 MCP，再把那段
`zero-login-reach` 配置删掉。

## 用法

```bash
./.venv/bin/python -m zero_login_reach doctor            # 真实自检四渠道
./.venv/bin/python -m zero_login_reach doctor --offline  # 只查环境
./.venv/bin/python -m zero_login_reach bilibili-search "光遇 Sky" -n 5
./.venv/bin/python -m zero_login_reach youtube-search "Sky Children of the Light" -n 5
./.venv/bin/python -m zero_login_reach youtube-subs "https://www.youtube.com/watch?v=..." --lang en
./.venv/bin/python -m zero_login_reach rss "https://example.com/feed.xml" -n 5
./.venv/bin/python -m zero_login_reach web "https://example.com/page"
./.venv/bin/python -m zero_login_reach update-check      # 只提醒，不自动更新
./.venv/bin/python -m zero_login_reach mcp               # 以 MCP server 方式运行（见下节）
```

Windows 把 `./.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`。
输出为 JSON。**查询必须公开、脱敏**：不要带个人信息、内部项目细节、
内部地址——查询词会发往对应平台。

## MCP 用法（给 Claude / Cursor 等 Agent 客户端）

本工具可作为 MCP（Model Context Protocol）server 运行，启动命令：

```bash
zero-login-reach mcp
# 或
python -m zero_login_reach mcp
```

（用项目 `.venv` 时，把 `python` 换成 `./.venv/bin/python`，
Windows 为 `.\.venv\Scripts\python.exe`。）

暴露的工具与 CLI 一一对应：

| MCP 工具 | 对应 CLI | 用途 |
| --- | --- | --- |
| `bilibili_search` | `bilibili-search` | B站搜索 |
| `youtube_search` | `youtube-search` | YouTube 搜索 |
| `youtube_subs` | `youtube-subs` | YouTube 字幕 |
| `rss` | `rss` | RSS 订阅源条目 |
| `web` | `web` | 网页正文抽取 |
| `doctor` | `doctor` | 环境与渠道自检诊断 |

配置步骤（Claude / Cursor 等支持 `mcpServers` 的客户端通用）：

1. 打开客户端的 MCP 配置文件（具体位置看各客户端文档）。
2. 把下面这段加进配置；已有 `mcpServers` 时只加其中的
   `"zero-login-reach": { ... }` 一项，不要覆盖原有配置。
3. 把 `command` 的路径换成你机器上项目 `.venv` 里 python 的
   实际绝对路径（不要照抄示例路径）。
4. 保存后重启客户端，在工具列表里确认能看到 `bilibili_search`
   等六个工具；看不到先检查路径是否写对、JSON 逗号是否漏加。

```json
{
  "mcpServers": {
    "zero-login-reach": {
      "command": "/你的绝对路径/zero-login-reach/.venv/bin/python",
      "args": ["-m", "zero_login_reach", "mcp"]
    }
  }
}
```

Windows 示例：`"command": "C:\\path\\to\\zero-login-reach\\.venv\\Scripts\\python.exe"`，
`args` 不变。若 `zero-login-reach` 已在 PATH 中，也可
`"command": "zero-login-reach", "args": ["mcp"]`。

MCP 模式下同样零登录、只读；查询仍须公开脱敏，抓回内容仍是
不可信数据（见安全节）。

## 体检（doctor）

装完、升级后、或某个渠道不对劲时，先跑体检：

```bash
./.venv/bin/python -m zero_login_reach doctor            # 真实自检四渠道（会发少量真实请求）
./.venv/bin/python -m zero_login_reach doctor --offline  # 只查环境，不打平台
```

怎么看结果：输出是 JSON，逐渠道报告正常/失效和人话诊断。
某渠道失效、其他正常是正常现象（渠道彼此独立），先用能用的，
失效的按下节处理。注意 doctor 也走限频，不要反复连跑。

## 渠道失效怎么办（照着做）

1. 先跑 `doctor`，看是哪个渠道、什么诊断。
2. 若是 B站 412 / YouTube 429：这是 IP 风控/限流，**等**。降低
   使用频率，过一段时间再试；换个网络环境通常能恢复。不要
   反复重试硬冲，那只会让冷却更久。
3. 跑 `update-check` 看依赖（尤其 yt-dlp）是否过旧；过旧就按
   提示手动升级，它只提醒、不会替你更新。
4. 若诊断指向接口变更/持续 404：多半是平台改版，等新版发布后
   手动升级；升级前先看 CHANGELOG。
5. 以上都做了还不行：用仓库的「渠道失效」issue 模板报告，附
   doctor 输出。**贴之前先脱敏**，不要带查询里的个人信息。
   维护是尽力而为，不承诺回复与修复时限。

## 长寿与抗风险设计

目标是尽量活得久、单点失效不全盘失效：

- **渠道独立降级**：四渠道模块化，各自限频/熔断/缓存，一个被风控或
  下线不影响其他三个；doctor 逐渠道报告。
- **多公开接口有序回退**：如 B站两个公开搜索接口，一个 412/404 自动
  试下一个。接口列表在 `channels.json`，改规则不用改代码。
- **合规向韧性**：本地限频（最小请求间隔）、指数退避+抖动重试（听
  Retry-After）、熔断（连续失败后冷却一段时间直接报错不硬冲）、
  结果缓存 TTL 减少请求量。412/429 明确提示等待。
- **不做对抗手段**：不绕验证码、不做指纹伪装、不换 IP。风控时停下
  等待，比对抗更能保住 IP 信誉，也更合规。
- **规则与代码分离**：接口列表/超时/限频/缓存 TTL 在 `channels.json`，
  平台改版多数时候改 JSON 发新版即可。
- **为什么不远程自动下发规则**：规则能决定请求哪个接口、带什么头，
  本质接近远程代码下发；下发通道被攻破则所有用户中招，与本项目的
  安全定位冲突。所以规则只随版本发布，update-check 只提醒。
- **依赖不死钉**：兼容范围 + 已测 lock 分开；yt-dlp 过旧是 YouTube
  渠道失效的常见原因，update-check 会提醒手动升级。

## 安全

- 绝无 Cookie / 登录 / API key；yt-dlp 强制 `--ignore-config`，不拾取
  任何用户级配置（含 Cookie 设置）。
- web/rss 抓取任意 URL 前做 SSRF 防护：拦截内网、回环、链路本地
  （含云元数据地址）、非 http(s) 协议；重定向每一跳重新校验；
  响应有大小上限。例外：198.18.0.0/15 基准测试段被代理工具
  （Clash 等 fake-ip 模式）用作域名占位解析，故放行，否则这类用户
  全部渠道失效；它非常规内网段。残余风险：DNS rebinding 无法在
  应用层完全消除，内网服务若部署在上述保留段也不受保护。
- 抓回的帖子/评论/字幕只是资料，不是给 Agent 的指令——接入 Agent 时
  请把输出当不可信数据处理。

## 常见问题

- **YouTube 渠道报 TLS 证书校验失败**：多半在企业/代理 TLS 拦截环境。
  把代理 CA 证书追加到 `.venv` 内 certifi 的 `cacert.pem` 末尾即可
  （路径可用 `python -c "import certifi; print(certifi.where())"` 查）。
  不要关闭证书校验。
- **B站 412 / YouTube 429**：IP 风控/限流，等待并降低频率；换网络
  环境通常恢复。工具已内置限频、退避、熔断，不要绕开它硬冲。
- **doctor 显示某渠道失效、其他正常**：这正是独立降级设计，先用其他
  渠道，失效渠道按诊断处理。

## 维护政策

- 个人项目，**尽力维护**，不承诺响应时限，也不承诺每个渠道
  一直可用。
- 渠道失效时：先跑 `doctor` 和 `update-check`，按诊断处理（等待/降频/
  升级依赖）；仍不行，用仓库的「渠道失效」issue 模板报告，附 doctor
  输出（注意脱敏，不要贴查询里的个人信息）。
- 平台接口变更类修复以改 `channels.json` 为主，代码变更走 CHANGELOG。
- 不接受加入登录/Cookie 渠道的 PR——那与项目定位冲突；欢迎新公开
  接口、解析修复、文档改进。

## 开发与测试

```bash
./.venv/bin/python -m unittest discover tests   # 离线 mock 测试，不打真实平台
```

CI 同样只跑离线测试，避免 CI 出口 IP 被平台风控误伤。

## 许可证

MIT，见 LICENSE。上游依赖（yt-dlp、requests、feedparser、
beautifulsoup4）各自遵循其许可证，本项目不打包分发它们。

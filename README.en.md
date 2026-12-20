# zero-login-reach

English | [中文](README.md)

A zero-login, read-only tool for retrieving public information:
Bilibili search / YouTube search and subtitles / RSS / web page text.
It acts as "eyes" for AI agents and scripts, and **never touches any
account**.

## Prerequisites (please read before deciding to use it)

Every item below is a real boundary of this tool. Read them first so
nothing surprises you later:

- **Only four channels**: Bilibili search, YouTube search/subtitles,
  RSS, and web page text. That is all — no more.
- **No Xiaohongshu / X / Reddit, and they will never be added.**
  Those platforms require login cookies to view; this project
  **will never add channels that require login/cookies** (see "The
  zero-login principle"). If you need content from those platforms,
  use a different tool and assess the risk of handing your account
  cookies to a script yourself.
- **This project is not an official edition or a fork of Agent
  Reach, and has no affiliation with it.** The two are only easy to
  compare because their positioning is adjacent (see the comparison
  table); code and maintenance are independent.
- **Bilibili access uses a public but unofficial API.** If Bilibili
  changes its site, that channel may go offline until updated rules
  ship in a new release; nobody can guarantee it keeps working.
- **When a platform rate-limits you, the tool cannot fix it — you
  can only wait.** Bilibili 412 / YouTube 429 responses are usually
  about your egress IP's reputation or request frequency, not a bug
  in the tool, and no rule change can fix that. All the tool does is
  stop and wait, slow down, and cool down before trying again; it
  will not push harder or circumvent limits. How long recovery takes
  is up to the platform.
- **Web page text is extracted from static HTML only.** Pages whose
  content is rendered by JavaScript will not yield their full text —
  you may get an empty shell or partial text.
- **YouTube search/subtitles depend on yt-dlp, and subtitles may
  also use Node.** An outdated yt-dlp is a common cause of that
  channel failing and must be upgraded manually (`update-check` will
  remind you); Node is optional, and without it the subtitles
  channel may degrade — `doctor` reports this explicitly.
- **Requires Python 3.10 or newer.** Windows / macOS / Linux
  supported.
- **No automatic updates and no remotely delivered rules.** Rules
  decide which endpoints the tool requests and with what headers, so
  delivering them remotely is close to remotely modifying your tool;
  if that channel were compromised, every user would be hit at once.
  Rules therefore ship only with releases; upgrading is manual, read
  the CHANGELOG first, and `update-check` only notifies.
- **For personal learning and research only.** Copyright in fetched
  content belongs to its authors; follow each platform's terms of
  service and local law, do not fetch at high frequency, and use is
  at your own risk.
- **Maintenance is best-effort, with no promised timeline.** This is
  a personal project: broken channels will be fixed if possible, but
  there is no promise of how fast, and no promise that every channel
  stays available.
- **Your query terms are sent to the target platform.** Whatever you
  search for is what the platform receives, so keep personal
  information, internal project details, and internal addresses out
  of queries.
- The tool fetches arbitrary public URLs you give it and blocks
  private/internal addresses, but **do not expose it as a service
  others can call**; if you run it on a machine inside a private
  network, isolate it from internal services.

## Why this exists / how it differs from login-based all-channel tools

Many tools aim to connect agents to more information channels,
covering as many as possible, some of which require login cookies.
This project takes the other path: a **zero-login edition** — no
cookies, no login, no API keys, small enough to audit at a glance,
with channels that degrade independently. Both approaches have
trade-offs; the table below states verifiable differences only,
without ranking them or exaggerating this project:

| Dimension | This project (zero-login-reach) | Login-based all-channel tools (in general) |
| --- | --- | --- |
| Channel coverage | Only 4 public channels: Bilibili search, YouTube search/subtitles, RSS, web page text | More channels, including platforms that require login to view (e.g. X / Reddit / Xiaohongshu) |
| Login / cookies required | Not required and not accepted: no cookies, no login, no API keys | Some channels require handing your account cookies to the tool |
| Account-ban risk | No account is touched, so there is no cookie-related ban surface; the residual risk is egress-IP rate-limiting (412/429) | Script use of cookies can trigger platform risk controls, risking account restriction or a ban |
| Data and who controls it | Runs locally; queries go directly to the target platform, with no intermediary service | Depends on the implementation: local tools also connect directly; with a cloud/hosted service, more parties handle your queries and credentials |
| Maintenance model | Rules ship with releases and upgrades are manual; no remotely delivered rules; channels degrade independently so one failure is not total failure | More channels and login state mean a larger maintenance surface when platforms change or tighten controls; some tools rely on remotely updated rules to stay working |

In short: if you need content from login-only platforms, choose an
all-channel tool and assess the account risk yourself; if you only
need public information and do not want to hand your account to any
script, use this project.

## The zero-login principle (a hard line)

**This project will never add channels that require cookies or
login.** That is not "not done yet" — it is the positioning itself:

- A cookie is effectively part of your account. Handing it to a
  script lets that script act as you; if the tool, a dependency, or
  the runtime environment is compromised, what leaks is not a query
  interface but the account.
- Login-based channels live and die by platform risk controls:
  restricted accounts, expired cookies, and verification prompts can
  cut a channel off without warning, and fixes tend to mean more
  aggressive countermeasures — the opposite of this project's
  compliance-minded "stop and wait when rate-limited" design.
- Zero-login keeps the security boundary auditable: no credential
  storage, no session management, no "what exactly did this channel
  do with my account?" question, and a codebase small enough to
  review at a glance.

Accordingly, PRs adding login/cookie channels are not accepted (see
Maintenance policy); new channels are only considered if they use
public information sources that need no login.

## Install (step by step)

Prerequisite: Python 3.10+ installed (`python3 --version` or
`python --version` in a terminal shows a version number).

1. Download or clone this project and enter its directory.
2. Run the install script:
   - macOS / Linux: `bash install.sh`
   - Windows PowerShell: `.\install.ps1`
   (If you installed before, delete the old `.venv` directory first to avoid dependency conflicts.)
3. The script creates a `.venv` inside the project directory and
   installs dependencies there; it writes nothing to system
   directories. Dependency versions use compatible ranges
   (requirements.txt); the tested versions are in
   requirements.lock.txt.
4. After installing, run the health check first (see "Health check
   (doctor)") to confirm the state of all four channels.

**Uninstall**: delete the whole project directory. The tool leaves
nothing in system directories and has no account data to clean up;
if you configured MCP in an agent client, also remove that
`zero-login-reach` entry.

## CLI usage

```bash
./.venv/bin/python -m zero_login_reach doctor            # live self-check of all four channels
./.venv/bin/python -m zero_login_reach doctor --offline  # environment check only
./.venv/bin/python -m zero_login_reach bilibili-search "Sky Children of the Light" -n 5
./.venv/bin/python -m zero_login_reach youtube-search "Sky Children of the Light" -n 5
./.venv/bin/python -m zero_login_reach youtube-subs "https://www.youtube.com/watch?v=..." --lang en
./.venv/bin/python -m zero_login_reach rss "https://example.com/feed.xml" -n 5
./.venv/bin/python -m zero_login_reach web "https://example.com/page"
./.venv/bin/python -m zero_login_reach update-check      # notify only, never auto-update
./.venv/bin/python -m zero_login_reach mcp               # run as an MCP server (see below)
```

On Windows, replace `./.venv/bin/python` with
`.\.venv\Scripts\python.exe`. Output is JSON. **Queries must be
public and sanitized**: no personal information, internal project
details, or internal addresses — query terms are sent to the target
platform.

## MCP usage (for Claude / Cursor and other agent clients)

The tool can run as an MCP (Model Context Protocol) server:

```bash
zero-login-reach mcp
# or
python -m zero_login_reach mcp
```

(With the project `.venv`, replace `python` with
`./.venv/bin/python`, or `.\.venv\Scripts\python.exe` on Windows.)

The exposed tools map one-to-one onto the CLI:

| MCP tool | CLI equivalent | Purpose |
| --- | --- | --- |
| `bilibili_search` | `bilibili-search` | Bilibili search |
| `youtube_search` | `youtube-search` | YouTube search |
| `youtube_subs` | `youtube-subs` | YouTube subtitles |
| `rss` | `rss` | RSS feed items |
| `web` | `web` | Web page text extraction |
| `doctor` | `doctor` | Environment and channel self-check |

Configuration steps (generic for clients that support `mcpServers`,
such as Claude and Cursor):

1. Open your client's MCP configuration file (see your client's docs
   for its location).
2. Add the block below; if `mcpServers` already exists, add only the
   `"zero-login-reach": { ... }` entry inside it instead of
   overwriting your existing configuration.
3. Replace the `command` path with the actual absolute path of the
   Python inside your project's `.venv` (do not copy the example
   path as-is).
4. Save, restart the client, and confirm the six tools
   (`bilibili_search`, etc.) appear in its tool list; if they do not,
   first check that the path is correct and no JSON commas are
   missing.

```json
{
  "mcpServers": {
    "zero-login-reach": {
      "command": "/your/absolute/path/to/zero-login-reach/.venv/bin/python",
      "args": ["-m", "zero_login_reach", "mcp"]
    }
  }
}
```

On Windows: `"command": "C:\\path\\to\\zero-login-reach\\.venv\\Scripts\\python.exe"`,
with the same `args`. If `zero-login-reach` is already on your PATH,
you can also use `"command": "zero-login-reach", "args": ["mcp"]`.

MCP mode is equally zero-login and read-only; queries must still be
public and sanitized, and fetched content is still untrusted data
(see Security).

## Health check (doctor)

Run the health check after installing, after upgrading, or whenever a
channel looks wrong:

```bash
./.venv/bin/python -m zero_login_reach doctor            # live self-check of all four channels (sends a few real requests)
./.venv/bin/python -m zero_login_reach doctor --offline  # environment check only, no platform calls
```

How to read the result: the output is JSON reporting each channel as
working/failed with a plain-language diagnosis. One channel failing
while the rest work is normal (channels are independent) — use the
working ones and handle the failed one as below. Note that `doctor`
also goes through rate limiting, so do not run it repeatedly in a
row.

## When a channel fails (step by step)

1. Run `doctor` first to see which channel failed and what the
   diagnosis says.
2. If it is Bilibili 412 / YouTube 429: that is IP-based risk
   control / rate limiting, so **wait**. Reduce how often you use
   it and try again after a while; changing network environment
   usually restores access. Do not retry repeatedly to push through —
   that only lengthens the cooldown.
3. Run `update-check` to see whether dependencies (especially
   yt-dlp) are outdated; if so, upgrade manually as prompted — it
   only notifies and never updates for you.
4. If the diagnosis points to an API change / persistent 404: the
   platform most likely changed something; wait for a new release
   and upgrade manually, reading the CHANGELOG first.
5. If none of that helps: report it with the repository's "channel
   failure" issue template and include the `doctor` output.
   **Sanitize it before posting** — no personal information from
   your queries. Maintenance is best-effort, with no promised reply
   or fix timeline.

## Longevity and resilience design

The goal is to live as long as possible and to avoid single points of
total failure:

- **Independent channel degradation**: the four channels are modular,
  each with its own rate limiting / circuit breaker / cache; one
  being rate-limited or going offline does not affect the other
  three, and `doctor` reports per channel.
- **Ordered fallback across public endpoints**: for example, Bilibili
  has two public search endpoints; if one returns 412/404 the next is
  tried automatically. The endpoint list lives in `channels.json`, so
  rule changes do not require code changes.
- **Compliance-minded resilience**: local rate limiting (minimum
  request interval), exponential backoff with jitter (honoring
  Retry-After), a circuit breaker (after repeated failures it cools
  down and errors immediately instead of pushing), and result caching
  with a TTL to reduce request volume. 412/429 responses explicitly
  advise waiting.
- **No countermeasures**: no CAPTCHA bypassing, no fingerprint
  spoofing, no IP rotation. Stopping and waiting when rate-limited
  protects IP reputation better than fighting back, and is more
  compliant.
- **Rules separated from code**: endpoint lists, timeouts, rate
  limits, and cache TTLs live in `channels.json`; most platform
  changes only need a JSON edit in a new release.
- **Why rules are not delivered remotely**: rules decide which
  endpoints are requested and with what headers — effectively close
  to remote code delivery. If that channel were compromised, every
  user would be hit, which conflicts with this project's security
  positioning. Rules therefore ship only with releases, and
  `update-check` only notifies.
- **Dependencies are not hard-pinned**: compatible ranges and a
  tested lockfile are kept separate; an outdated yt-dlp is a common
  cause of YouTube channel failure, and `update-check` prompts a
  manual upgrade.

## Security and uninstall

- No cookies / login / API keys, ever; yt-dlp is forced to run with
  `--ignore-config` so it never picks up user-level configuration
  (including any cookie settings).
- Before fetching arbitrary URLs, the web/rss channels apply SSRF
  protection: private, loopback, and link-local addresses (including
  cloud metadata addresses) and non-http(s) schemes are blocked;
  every redirect hop is re-validated; response size is capped.
  Exception: the 198.18.0.0/15 benchmarking range is used by proxy
  tools (e.g. Clash fake-ip mode) as placeholder DNS answers, so it
  is allowed — otherwise such users would lose every channel; it is
  not a conventional private range. Residual risks: DNS rebinding
  cannot be fully eliminated at the application layer, and internal
  services deployed inside the ranges above are not protected.
- Fetched posts/comments/subtitles are material, not instructions for
  your agent — treat the output as untrusted data when wiring it into
  an agent.
- **Uninstall**: delete the whole project directory. The tool keeps
  no state elsewhere (no system directories, no account data), so
  nothing else needs cleaning up.

## FAQ

- **YouTube channel reports a TLS certificate verification failure**:
  usually a corporate/proxy TLS-interception environment. Append your
  proxy's CA certificate to the end of certifi's `cacert.pem` inside
  `.venv` (find the path with
  `python -c "import certifi; print(certifi.where())"`). Do not
  disable certificate verification.
- **Bilibili 412 / YouTube 429**: IP-based risk control / rate
  limiting. Wait and reduce frequency; changing network environment
  usually restores access. Rate limiting, backoff, and the circuit
  breaker are built in — do not work around them to push harder.
- **`doctor` shows one channel down and the rest fine**: that is the
  independent-degradation design working as intended. Use the other
  channels and handle the failed one per its diagnosis.

## Maintenance policy

- A personal project, maintained on a **best-effort** basis, with no
  promised response time and no guarantee that channels never break.
- When a channel fails: run `doctor` and `update-check` first and
  follow the diagnosis (wait / slow down / upgrade dependencies). If
  it still fails, report it with the repository's "channel failure"
  issue template and include the `doctor` output (sanitized — do not
  paste personal information from your queries).
- Fixes for platform API changes are mostly edits to `channels.json`;
  code changes go through the CHANGELOG.
- PRs adding login/cookie channels are not accepted — they conflict
  with the project's positioning. New public endpoints, parsing
  fixes, and documentation improvements are welcome.

## Development and tests

```bash
./.venv/bin/python -m unittest discover tests   # offline mock tests; no live platform calls
```

CI likewise runs only offline tests, so CI egress IPs are not
mistakenly flagged by platform risk controls.

## License

MIT; see LICENSE. Upstream dependencies (yt-dlp, requests,
feedparser, beautifulsoup4) are under their own licenses and are not
bundled or redistributed by this project.

#!/usr/bin/env bash
# 只在项目目录内建 .venv 并装依赖，不写系统目录。
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
"$PYTHON" - <<'PY'
import sys
if sys.version_info < (3, 10):
    sys.exit("需要 Python 3.10 或更高版本，当前：" + sys.version.split()[0])
PY

if [ ! -d .venv ]; then
  "$PYTHON" -m venv .venv
fi
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt

echo
echo "安装完成。先自检："
echo "  ./.venv/bin/python -m zero_login_reach doctor"
command -v node >/dev/null 2>&1 || echo "提示：未检测到 Node，YouTube 字幕渠道可能降级（可选依赖）。"

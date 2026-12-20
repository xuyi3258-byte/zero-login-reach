# 只在项目目录内建 .venv 并装依赖，不写系统目录。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }
& $Python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else '需要 Python 3.10 或更高版本')"

if (-not (Test-Path .venv)) {
    & $Python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host ""
Write-Host "安装完成。先自检："
Write-Host "  .\.venv\Scripts\python.exe -m zero_login_reach doctor"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "提示：未检测到 Node，YouTube 字幕渠道可能降级（可选依赖）。"
}

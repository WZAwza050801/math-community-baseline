param(
  [ValidateRange(1, 65535)]
  [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
. (Join-Path $workspace 'enter-community-env.ps1')

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  throw '未找到 uv。请先按 community-web\README.md 恢复 Python 3.12 和 uv。'
}

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
$listener.ExclusiveAddressUse = $true
try {
  $listener.Start()
} catch {
  throw "本机端口 $Port 已被占用，未改动正在运行的服务。可指定其他端口，例如 .\start-demo.ps1 -Port 8997。小程序默认仍访问 8000。"
} finally {
  $listener.Stop()
}

$dataDir = Join-Path $env:LOCALAPPDATA 'MathCommunityDemo'
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$env:SITE_ENV = 'dev'
$env:DEMO_FIXTURES = '1'
$env:COMMUNITY_DB = Join-Path $dataDir "demo-$Port.sqlite"
$env:SESSION_SECRET = 'dev-only-secret'
$env:PUBLIC_ORIGIN = "http://127.0.0.1:$Port"

Write-Host "数学社区合成数据演示：$env:PUBLIC_ORIGIN"
Write-Host "本机演示数据库：$env:COMMUNITY_DB"
Write-Host '请勿录入真实个人或研究数据。关闭此窗口或按 Ctrl+C 停止服务。'
if ($Port -ne 8000) { Write-Host '注意：微信小程序默认仍访问 127.0.0.1:8000，不会自动连接此端口。' }

Push-Location $PSScriptRoot
try {
  & uv run --locked uvicorn site_app.main:app --host 127.0.0.1 --port $Port
  if ($LASTEXITCODE -ne 0) { throw "网站进程退出，代码 $LASTEXITCODE。" }
} finally {
  Pop-Location
}

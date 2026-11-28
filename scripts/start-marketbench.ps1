param([int]$Port = 0)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$settings = @{ MARKETBENCH_PORT = '8000'; MARKETBENCH_DB = 'data/marketbench.sqlite3' }
$envFile = Join-Path $projectRoot '.env'
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        if ($line -match '^\s*(MARKETBENCH_PORT|MARKETBENCH_DB)=(.*)$') {
            $settings[$Matches[1]] = $Matches[2].Trim()
        }
    }
}
if ($Port -ne 0) { $settings.MARKETBENCH_PORT = [string]$Port }

$portNumber = 0
if (-not [int]::TryParse($settings.MARKETBENCH_PORT, [ref]$portNumber) -or $portNumber -lt 1 -or $portNumber -gt 65535) {
    throw 'MARKETBENCH_PORT 必须是 1 到 65535 的端口号'
}
if (Get-NetTCPConnection -LocalPort $portNumber -State Listen -ErrorAction SilentlyContinue) {
    throw "端口 $portNumber 已被占用，请在 .env 修改 MARKETBENCH_PORT 或使用 -Port 参数"
}
$python = Join-Path $projectRoot '.venv/Scripts/python.exe'
$frontend = Join-Path $projectRoot 'frontend/dist/index.html'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $frontend)) {
    throw '依赖或前端构建不存在；先按 README 的“启动”章节安装并运行 npm run build'
}

$database = $settings.MARKETBENCH_DB
if (-not [System.IO.Path]::IsPathRooted($database)) {
    $database = Join-Path $projectRoot $database
}
$env:MARKETBENCH_DB = [System.IO.Path]::GetFullPath($database)
$env:PYTHONPATH = Join-Path $projectRoot 'backend'
Set-Location -LiteralPath $projectRoot
Write-Host "MarketBench: http://127.0.0.1:$portNumber"
& $python -m uvicorn marketbench.api:app --host 127.0.0.1 --port $portNumber
if ($LASTEXITCODE -ne 0) { throw "MarketBench 服务启动失败，退出码 $LASTEXITCODE" }

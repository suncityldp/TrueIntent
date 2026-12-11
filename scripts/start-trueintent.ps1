param(
    [int]$Port = 0,
    [switch]$Lan
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$settings = @{ TRUEINTENT_PORT = '8000'; TRUEINTENT_DB = 'data/trueintent.sqlite3' }
$legacyPort = $null
$legacyDb = $null
$envFile = Join-Path $projectRoot '.env'
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        if ($line -match '^\s*(TRUEINTENT_PORT|TRUEINTENT_DB)=(.*)$') {
            $settings[$Matches[1]] = $Matches[2].Trim()
        } elseif ($line -match '^\s*MARKETBENCH_PORT=(.*)$') {
            $legacyPort = $Matches[1].Trim()
        } elseif ($line -match '^\s*MARKETBENCH_DB=(.*)$') {
            $legacyDb = $Matches[1].Trim()
        }
    }
}
if ($legacyPort -and $settings.TRUEINTENT_PORT -eq '8000') { $settings.TRUEINTENT_PORT = $legacyPort }
if ($legacyDb -and $settings.TRUEINTENT_DB -eq 'data/trueintent.sqlite3') { $settings.TRUEINTENT_DB = $legacyDb }
if ($Port -ne 0) { $settings.TRUEINTENT_PORT = [string]$Port }

$portNumber = 0
if (-not [int]::TryParse($settings.TRUEINTENT_PORT, [ref]$portNumber) -or $portNumber -lt 1 -or $portNumber -gt 65535) {
    throw 'TRUEINTENT_PORT 必须是 1 到 65535 的端口号'
}
if (Get-NetTCPConnection -LocalPort $portNumber -State Listen -ErrorAction SilentlyContinue) {
    throw "端口 $portNumber 已被占用，请在 .env 修改 TRUEINTENT_PORT 或使用 -Port 参数"
}
$python = Join-Path $projectRoot '.venv/Scripts/python.exe'
$frontend = Join-Path $projectRoot 'frontend/dist/index.html'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $frontend)) {
    throw '依赖或前端构建不存在；先按 README 的“启动”章节安装并运行 npm run build'
}

$database = $settings.TRUEINTENT_DB
if (-not [System.IO.Path]::IsPathRooted($database)) {
    $database = Join-Path $projectRoot $database
}
$env:TRUEINTENT_DB = [System.IO.Path]::GetFullPath($database)
$env:PYTHONPATH = Join-Path $projectRoot 'backend'
Set-Location -LiteralPath $projectRoot
$bindHost = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
Write-Host "TrueIntent: http://127.0.0.1:$portNumber"
if ($Lan) {
    $lanIp = & $python -c "from trueintent.mobile_ingest import detect_lan_ipv4; print(detect_lan_ipv4())" 2>$null
    if ($lanIp -and $lanIp -ne '127.0.0.1') {
        Write-Host "TrueIntent LAN (for phone QR upload): http://${lanIp}:$portNumber"
    } else {
        Write-Host "TrueIntent LAN mode active on 0.0.0.0:$portNumber (check your PC Wi-Fi IPv4)"
    }
}
& $python -m uvicorn trueintent.api:app --host $bindHost --port $portNumber
if ($LASTEXITCODE -ne 0) { throw "TrueIntent 服务启动失败，退出码 $LASTEXITCODE" }

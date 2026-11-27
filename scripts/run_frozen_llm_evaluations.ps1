param([int]$UpworthyProcessId)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
Set-Location $projectRoot
$env:PYTHONPATH = Join-Path $projectRoot 'backend'

if ($UpworthyProcessId -gt 0) {
    Wait-Process -Id $UpworthyProcessId -ErrorAction SilentlyContinue
}

& $python scripts/evaluate_upworthy_llm.py --protocol reports/upworthy-llm-holdout-protocol.json
if ($LASTEXITCODE -ne 0) { throw 'Upworthy 留出评测未完成' }

& $python scripts/evaluate_twin_purchase_llm.py
if ($LASTEXITCODE -ne 0) { throw 'Twin 商品购买题评测未完成' }

& $python scripts/evaluate_aa_stability.py
if ($LASTEXITCODE -ne 0) { throw 'A/A 控制实验未完成' }

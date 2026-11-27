param([int]$EvaluationProcessId)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
Set-Location $projectRoot
$env:PYTHONPATH = Join-Path $projectRoot 'backend'

if ($EvaluationProcessId -gt 0) {
    Wait-Process -Id $EvaluationProcessId -ErrorAction SilentlyContinue
}

$aaReportPath = Join-Path $projectRoot 'reports\aa-stability.json'
if (-not (Test-Path $aaReportPath)) { throw 'A/A 报告尚未生成，语义等价控制未启动' }
$aaReport = Get-Content $aaReportPath -Raw | ConvertFrom-Json
if ($aaReport.evaluation_status -ne 'exploratory_aa_complete') { throw 'A/A 控制实验未完整结束，语义等价控制未启动' }

& $python scripts/evaluate_aa_stability.py --protocol reports/semantic-equivalence-protocol.json
if ($LASTEXITCODE -ne 0) { throw '语义等价控制实验未完成' }

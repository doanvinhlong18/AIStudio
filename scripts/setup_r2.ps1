param()
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$env:PYTHONUTF8='1'
$python=Join-Path $projectRoot '.venv\Scripts\python.exe'
if(!(Test-Path -LiteralPath $python)){throw 'Run project setup first to create .venv.'}
$toolsPython=$python
& $toolsPython -m pip install --disable-pip-version-check -r (Join-Path $projectRoot 'requirements-r2.lock')
if($LASTEXITCODE -ne 0){throw 'R2 dependency installation failed.'}
Write-Output 'R2 tools installed locally. Use .venv\Scripts\python.exe scripts/r2_storage.py status'

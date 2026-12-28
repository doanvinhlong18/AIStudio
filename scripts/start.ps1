param([switch]$Production, [int]$WebPort=3100)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$projectRoot=Split-Path -Parent $PSScriptRoot
$pythonExe=Join-Path $projectRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $pythonExe)) { throw 'Chạy scripts/setup.ps1 trước.' }
$runDir=Join-Path $projectRoot '.runtime'
New-Item -ItemType Directory -Path $runDir -Force | Out-Null
$pidFile=Join-Path $runDir 'processes.json'
if (Test-Path -LiteralPath $pidFile) {
    $existing=Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
    foreach($entry in $existing) { if(Get-Process -Id $entry.pid -ErrorAction SilentlyContinue){ throw 'Studio đã có tiến trình đang chạy. Dùng scripts/stop.ps1 trước.' } }
}
$entries=@()
foreach($service in @(
    @{name='api';exe=$pythonExe;arguments=@('-m','uvicorn','studio.api:app','--host','127.0.0.1','--port','8000')},
    @{name='worker';exe=$pythonExe;arguments=@('-m','studio.worker')},
    @{name='web';exe='cmd.exe';arguments=@('/c',$(if($Production){"npm run start --workspace @studio/web -- --port $WebPort"}else{"npm run dev --workspace @studio/web -- --port $WebPort"}))}
)) {
    $process=Start-Process -FilePath $service.exe -ArgumentList $service.arguments -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir ($service.name+'.log')) -RedirectStandardError (Join-Path $runDir ($service.name+'.error.log'))
    $entries+=@{name=$service.name;pid=$process.Id;started=$process.StartTime.ToUniversalTime().ToString('o')}
}
$entries | ConvertTo-Json | Set-Content -LiteralPath $pidFile
Write-Output "Studio: http://127.0.0.1:$WebPort · API: http://127.0.0.1:8000/docs"

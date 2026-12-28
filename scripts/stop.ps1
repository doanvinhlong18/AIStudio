$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$pidFile=Join-Path $projectRoot '.runtime\processes.json'
if (!(Test-Path -LiteralPath $pidFile)){ Write-Output 'Không có tiến trình studio được ghi nhận.';exit }
$entries=Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
foreach($entry in $entries){
    $process=Get-Process -Id $entry.pid -ErrorAction SilentlyContinue
    if($process -and $process.StartTime.ToUniversalTime().Ticks -eq ([DateTimeOffset]$entry.started).UtcDateTime.Ticks){
        if($entry.name -eq 'worker'){
            # Forced termination is recoverable: queued work returns after its 60-second lease expires.
            Write-Output 'Worker phục hồi các công việc chưa xong ở lần khởi động tiếp theo.'
        }
        taskkill.exe /PID $entry.pid /T /F | Out-Null
        if($LASTEXITCODE -ne 0){throw "Khong dung duoc tien trinh $($entry.pid); giu nguyen PID record."}
    }
}
Remove-Item -LiteralPath $pidFile
Write-Output 'Đã dừng các tiến trình của studio.'

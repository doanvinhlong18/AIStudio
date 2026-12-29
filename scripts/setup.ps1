param(
    [switch]$InstallPrerequisites,
    [ValidateSet('router','native')][string]$Runtime,
    [switch]$SkipModel,
    [switch]$SkipBrowser,
    [switch]$SkipBuild,
    [switch]$SkipSpritegen,
    [switch]$Check
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

function Refresh-ExecutablePath {
    $env:Path=$env:Path+';'+[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
}

function Find-Python311 {
    foreach($name in @('python','python3')) {
        $command=Get-Command $name -ErrorAction SilentlyContinue
        if($command -and $command.Source -notlike '*\Microsoft\WindowsApps\python*.exe') {
            $version=& $command.Source -c 'import sys; print(str(sys.version_info.major)+chr(46)+str(sys.version_info.minor))' 2>$null
            if($LASTEXITCODE -eq 0 -and $version -eq '3.11'){return $command.Source}
        }
    }
    $launcher=Get-Command py -ErrorAction SilentlyContinue
    if($launcher) {
        $found=$null
        try { $found=& $launcher.Source -3.11 -c 'import sys; print(sys.executable)' 2>$null } catch {}
        if($LASTEXITCODE -eq 0 -and $found -and (Test-Path -LiteralPath $found)){return $found}
    }
    $uv=Get-Command uv -ErrorAction SilentlyContinue
    if($uv) {
        $found=$null
        try { $found=& $uv.Source python find 3.11 2>$null } catch {}
        if($LASTEXITCODE -eq 0 -and $found -and (Test-Path -LiteralPath $found)){return $found}
    }
    return $null
}

function Install-RequiredPackage([string]$PackageId) {
    if(!(Get-Command winget -ErrorAction SilentlyContinue)){throw 'winget missing. Install Python 3.11, Node.js LTS and FFmpeg manually; see README.md.'}
    & winget install --id $PackageId --exact --source winget
    if($LASTEXITCODE -ne 0){throw "winget could not install $PackageId"}
    Refresh-ExecutablePath
}

$pythonExe=Find-Python311
if($InstallPrerequisites -and !$Check) {
    if(!$pythonExe){Install-RequiredPackage 'Python.Python.3.11'; $pythonExe=Find-Python311}
    $nodeReady=$false
    $nodeCommand=Get-Command node -ErrorAction SilentlyContinue
    if($nodeCommand){
        $nodeVersion=& $nodeCommand.Source --version
        $nodeMajor=[int](($nodeVersion.TrimStart('v') -split '\.')[0])
        $nodeReady=$LASTEXITCODE -eq 0 -and $nodeMajor -ge 22 -and $nodeMajor -lt 27
    }
    if(!$nodeReady -or !(Get-Command npm -ErrorAction SilentlyContinue)){
        Install-RequiredPackage 'OpenJS.NodeJS.LTS'
    }
    if(!(Get-Command ffmpeg -ErrorAction SilentlyContinue) -or !(Get-Command ffprobe -ErrorAction SilentlyContinue)){
        Install-RequiredPackage 'Gyan.FFmpeg'
    }
}
if(!$pythonExe){throw 'Python 3.11 missing. Rerun with -InstallPrerequisites, or install Python 3.11 and reopen PowerShell.'}

$setupArguments=@('scripts/setup.py')
if($Runtime){$setupArguments+=@('--runtime',$Runtime)}
if($SkipModel){$setupArguments+='--skip-model'}
if($SkipBrowser){$setupArguments+='--skip-browser'}
if($SkipBuild){$setupArguments+='--skip-build'}
if($SkipSpritegen){$setupArguments+='--skip-spritegen'}
if($Check){$setupArguments+='--check'}
& $pythonExe @setupArguments
if($LASTEXITCODE -ne 0){throw 'Setup failed. Resolve the reported error, then rerun the same command.'}

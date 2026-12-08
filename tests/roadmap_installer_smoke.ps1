param([Parameter(Mandatory)][string]$PreviousSetup)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$repo = Split-Path $PSScriptRoot -Parent
$previous = (Resolve-Path -LiteralPath $PreviousSetup).Path
$current = (Resolve-Path (Join-Path $repo 'release/Toodle/Toodle-Setup.exe')).Path
$version = (Get-Content -LiteralPath (Join-Path $repo 'VERSION') -Raw).Trim()
$identity = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{4D872A93-FB60-4765-B63F-971187307504}_is1'
$desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Toodle.lnk'
if ((Test-Path -LiteralPath $identity) -or (Test-Path -LiteralPath $desktop)) {
    throw 'An existing Toodle installation or desktop shortcut is present. Use an isolated Windows account.'
}
$testId = [guid]::NewGuid().ToString('N').Substring(0,8)
$root = (New-Item -ItemType Directory -Path (Join-Path $repo "build/roadmap-installer-$testId")).FullName
$appFolder = Join-Path $root 'App'
$env:TOODLE_DATA_DIR = Join-Path $root 'Data'
$database = Join-Path $env:TOODLE_DATA_DIR 'cyber_mission.sqlite3'
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) "Toodle QA $testId"
$exe = Join-Path $appFolder 'Toodle.exe'
$uninstaller = Join-Path $appFolder 'unins000.exe'
$app = $null
$originalPath = $env:PATH
$python = (Get-Command python.exe).Source

function Invoke-Setup([string]$Installer, [string]$Log) {
    $arguments = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/MERGETASKS=!desktopicon',
        ('/DIR="' + $appFolder + '"'), ('/GROUP="Toodle QA ' + $testId + '"'), ('/LOG="' + $Log + '"'))
    $job = Start-Process -FilePath $Installer -ArgumentList $arguments -WindowStyle Hidden -PassThru -Wait
    if ($job.ExitCode -ne 0) { throw "Installer exited with $($job.ExitCode). See $Log." }
}

Push-Location $repo
try {
    Invoke-Setup $previous (Join-Path $root 'previous.log')
    if ((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion -ne '3.3.0') { throw 'Expected the Toodle 3.3.0 installer.' }
    @'
from cyber_mission.workspace import open_workspace
db = open_workspace()
db.save_task(None, None, {"title": "Version 3 user data"})
with db.conn:
    for table in ("task_dependencies", "roadmap_canvases", "roadmap_templates"):
        db.conn.execute(f"DROP TABLE {table}")
    db.conn.execute("ALTER TABLE tasks DROP COLUMN roadmap_blocked")
    db.conn.execute("DELETE FROM schema_migrations WHERE version=4")
    db.conn.execute("PRAGMA user_version=3")
db.close()
'@ | & $python -
    if ($LASTEXITCODE -ne 0) { throw 'The isolated migration fixture could not be created.' }
    Invoke-Setup $current (Join-Path $root 'upgrade.log')
    $metadata = (Get-Item -LiteralPath $exe).VersionInfo
    if ($metadata.ProductVersion -ne $version -or $metadata.CompanyName -ne 'Nimesh Alwis') {
        throw 'Unexpected product or publisher metadata.'
    }
    foreach ($file in @('Toodle.lnk','Toodle Classic.lnk')) {
        if (-not (Test-Path -LiteralPath (Join-Path $startMenu $file))) { throw "Missing Start Menu shortcut $file." }
    }

    $env:PATH = "$env:WINDIR\System32;$env:WINDIR"
    $app = Start-Process -FilePath $exe -PassThru -WindowStyle Hidden
    $verified = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        Start-Sleep -Milliseconds 500
        if ($app.HasExited) { throw "Installed Toodle exited early with code $($app.ExitCode)." }
        & $python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); sys.exit(0 if c.execute('PRAGMA user_version').fetchone()[0]==4 else 1)" $database
        if ($LASTEXITCODE -eq 0) { $verified = $true; break }
    }
    if (-not $verified) { throw 'The packaged app did not upgrade the isolated workspace.' }
    if (-not (Get-ChildItem -LiteralPath (Join-Path $env:TOODLE_DATA_DIR 'backups') -Filter 'before-roadmaps-v4-*.sqlite3')) {
        throw 'The migration snapshot was not created.'
    }
    & $python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); assert c.execute('SELECT title FROM tasks').fetchone()[0]=='Version 3 user data'" $database
    if ($LASTEXITCODE -ne 0) { throw 'The upgrade did not preserve the prior task.' }
    Write-Output "Installed Toodle $version opened without development tools on PATH and preserved schema 3 workspace data."
} finally {
    $env:PATH = $originalPath
    if ($app -and -not $app.HasExited) {
        [void]$app.CloseMainWindow()
        if (-not $app.WaitForExit(8000)) { Stop-Process -Id $app.Id }
    }
    if (Test-Path -LiteralPath $uninstaller) {
        $remove = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -WindowStyle Hidden -PassThru -Wait
        if ($remove.ExitCode -ne 0) { throw "Test uninstaller exited with $($remove.ExitCode)." }
    }
    Pop-Location
}
if ((Test-Path -LiteralPath $identity) -or (Test-Path -LiteralPath $exe) -or (Test-Path -LiteralPath $startMenu)) {
    throw 'The isolated test installation left registry, application, or shortcut entries.'
}
if (-not (Test-Path -LiteralPath $database)) { throw 'Uninstall removed the test workspace.' }
Write-Output 'Uninstall removed the isolated installation and kept the test workspace.'

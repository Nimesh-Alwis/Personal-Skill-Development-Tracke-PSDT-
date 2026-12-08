[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$InnoCompiler,
    [string]$WebView2Installer,
    [string]$SignTool,
    [string]$CertificateThumbprint,
    [switch]$ReuseFrontendDependencies
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE."
    }
}

Push-Location $PSScriptRoot
try {
    if (-not $InnoCompiler) {
        $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
        if ($command) {
            $InnoCompiler = $command.Source
        } else {
            $candidates = @(
                "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
                "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
                "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
                "$env:ProgramFiles\Inno Setup 7\ISCC.exe"
            )
            $InnoCompiler = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        }
    }
    if (-not $InnoCompiler -or -not (Test-Path -LiteralPath $InnoCompiler)) {
        throw 'Install Inno Setup 6.7 or newer, or pass -InnoCompiler.'
    }
    $InnoCompiler = (Resolve-Path -LiteralPath $InnoCompiler).Path
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install Node.js 22.12 or newer.' }
    Invoke-Checked $Python @('-c', "import struct,sys; assert sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8, 'Use 64-bit Python 3.12'; import PyInstaller,webview,customtkinter,openpyxl,tkinterdnd2,matplotlib,pystray")
    $version = (Get-Content -LiteralPath VERSION -Raw).Trim()
    if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'VERSION must contain a three-part release version.' }

    New-Item -ItemType Directory -Force -Path 'build/prerequisites','release/Toodle','release/Toodle/icons',
        'release/Toodle/docs','release/Toodle/templates' | Out-Null
    if (-not $WebView2Installer) {
        $WebView2Installer = 'build/prerequisites/MicrosoftEdgeWebview2Setup.exe'
        if (-not (Test-Path -LiteralPath $WebView2Installer)) {
            Invoke-WebRequest -UseBasicParsing 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $WebView2Installer
        }
    }
    $WebView2Installer = (Resolve-Path -LiteralPath $WebView2Installer).Path
    $runtimeSignature = Get-AuthenticodeSignature -LiteralPath $WebView2Installer
    if ($runtimeSignature.Status -ne 'Valid' -or $runtimeSignature.SignerCertificate.Subject -notmatch 'CN=Microsoft Corporation(?:,|$)') {
        throw 'Select an official Microsoft WebView2 bootstrapper or Evergreen Standalone installer with a valid signature.'
    }

    Invoke-Checked $Python @('-m', 'compileall', '-q', 'cyber_mission', 'desktop_main.py')
    Invoke-Checked $Python @('-m', 'unittest', 'discover', '-s', 'tests', '-q')
    if (-not $ReuseFrontendDependencies) {
        Invoke-Checked 'npm.cmd' @('--prefix','frontend','ci','--no-audit','--no-fund','--cache','.npm-cache')
    } else {
        Invoke-Checked 'npm.cmd' @('--prefix','frontend','ls','--depth=0')
    }
    Invoke-Checked 'npm.cmd' @('--prefix','frontend','test')
    Invoke-Checked 'npm.cmd' @('--prefix','frontend','run','build')
    $bundle = Join-Path (Get-Location).Path 'dist\Toodle'
    if (Test-Path -LiteralPath $bundle) {
        $expected = Join-Path (Resolve-Path -LiteralPath 'dist').Path 'Toodle'
        $item = Get-Item -LiteralPath $bundle
        if ($item.FullName -ne $expected -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Unexpected output directory $($item.FullName)"
        }
    }
    $env:PYINSTALLER_CONFIG_DIR = Join-Path (Get-Location).Path 'build/pyinstaller-cache'
    Invoke-Checked $Python @('-m','PyInstaller','--noconfirm','--workpath','build/Toodle','--distpath','dist','Toodle.spec')

    $app = Join-Path $bundle 'Toodle.exe'
    $release = (Resolve-Path 'release/Toodle').Path
    $setup = Join-Path $release 'Toodle-Setup.exe'
    if (-not (Test-Path -LiteralPath $app) -or (Get-Item -LiteralPath $app).VersionInfo.ProductVersion -ne $version) {
        throw 'The production executable is missing or has invalid version metadata.'
    }
    $unexpected = Get-ChildItem -LiteralPath $bundle -Recurse -File | Where-Object {
        $_.Name -match '^(\.env(?:\..*)?|\.git.*)$|\.(sqlite3?(?:-(?:wal|shm))?|db|pdb|log)$'
    }
    if ($unexpected) { throw "Unexpected files in the release bundle: $($unexpected.Name -join ', ')" }
    $compilerOptions = @("/DAppVersion=$version","/DWebViewInstaller=$WebView2Installer")
    if ($SignTool -or $CertificateThumbprint) {
        if (-not $SignTool -or $CertificateThumbprint -notmatch '^[0-9a-fA-F]{40}$') {
            throw 'Signing requires -SignTool and a certificate thumbprint from the certificate store.'
        }
        $SignTool = (Resolve-Path -LiteralPath $SignTool).Path
        $options = @('sign','/sha1',$CertificateThumbprint,'/fd','SHA256','/tr','http://timestamp.digicert.com','/td','SHA256')
        Invoke-Checked $SignTool ($options + $app)
        $compilerOptions += '/DToodleSigning'
        $compilerOptions += ('/SToodleSign=$q' + $SignTool + '$q ' + ($options -join ' ') + ' $q$f$q')
    }
    Invoke-Checked $InnoCompiler ($compilerOptions + 'Toodle_Installer.iss')
    if (-not (Test-Path -LiteralPath $setup) -or (Get-Item -LiteralPath $setup).Length -le 0) {
        throw 'Inno Setup did not produce the requested installer.'
    }
    if ($SignTool -and (Get-AuthenticodeSignature -LiteralPath $setup).Status -ne 'Valid') {
        throw 'The requested installer signature could not be verified.'
    }
    $portable = Join-Path $release 'Toodle-Portable-x64.zip'
    Invoke-Checked $Python @('-m','zipfile','-c',$portable,$bundle)
    Invoke-Checked $Python @('-m','zipfile','-t',$portable)
    Copy-Item -LiteralPath 'RELEASE_NOTES.md','INSTALLATION_GUIDE.md' -Destination $release
    Copy-Item -LiteralPath 'docs/roadmaps.md' -Destination (Join-Path $release 'docs')
    foreach ($extension in @('md','txt','json','csv','xlsx')) {
        Copy-Item -LiteralPath "templates/toodle-roadmap-example.$extension" -Destination (Join-Path $release 'templates')
    }
    Copy-Item -LiteralPath 'cyber_mission/assets/toodle.ico','cyber_mission/assets/toodle.png' -Destination (Join-Path $release 'icons')
    $hash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  Toodle-Setup.exe" | Set-Content -LiteralPath (Join-Path $release 'SHA256SUMS.txt') -Encoding ascii
    Write-Host "Standalone application $app"
    Write-Host "Installer $setup ($((Get-Item -LiteralPath $setup).Length) bytes)"
    Write-Host "Portable bundle $portable"
    Write-Host "SHA-256 $hash"
} finally {
    Pop-Location
}

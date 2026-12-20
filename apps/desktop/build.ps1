# Builds dist\BSM-AI-Setup.exe:  powershell -File apps\desktop\build.ps1 -Version 0.1.0
# Needs uv and Inno Setup 6 (ISCC.exe). The Hey BSM model is downloaded once into build\vosk-model.
param([Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
Set-Location $here

if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Version must look like 1.2.3, got '$Version'" }
$appVersion = (Select-String -Path main.py -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
$apiVersion = (Select-String -Path ..\api\app\pc_link.py -Pattern '^DESKTOP_VERSION = "(.+)"').Matches[0].Groups[1].Value
if ($appVersion -ne $Version -or $apiVersion -ne $Version) {
    throw "Version $Version must match main.py VERSION ($appVersion) and pc_link.DESKTOP_VERSION ($apiVersion)"
}

$modelUrl = "https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip"
$model = Join-Path $here "build\vosk-model"
if (-not (Test-Path (Join-Path $model "am"))) {
    New-Item -ItemType Directory -Force (Join-Path $here "build") | Out-Null
    $zip = Join-Path $here "build\vosk-model.zip"
    $unzip = Join-Path $here "build\vosk-unzip"
    Write-Host "Downloading the Hey BSM model..."
    Invoke-WebRequest -Uri $modelUrl -OutFile $zip
    Expand-Archive $zip $unzip -Force
    Move-Item (Join-Path $unzip "vosk-model-small-en-in-0.4") $model
    Remove-Item $zip, $unzip -Recurse -Force
}

# A build environment of its own (kept in build\venv between builds)
$venv = Join-Path $here "build\venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    uv venv --python 3.12 $venv
    if ($LASTEXITCODE -ne 0) { throw "uv venv failed" }
}
uv pip install --python (Join-Path $venv "Scripts\python.exe") -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "installing build packages failed" }

& (Join-Path $venv "Scripts\pyinstaller.exe") --noconfirm --clean --windowed --name "BSM AI" `
    --icon (Join-Path $here "bsm.ico") `
    --paths (Join-Path $here "..\pc_connector") `
    --add-data "$model;vosk-model" `
    --add-data "$(Join-Path $here 'start.html');." `
    --add-data "$(Join-Path $here 'bsm.ico');." `
    --hidden-import pystray._win32 --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 `
    --collect-all vosk `
    --distpath (Join-Path $here "build\dist") --workpath (Join-Path $here "build\work") `
    --specpath (Join-Path $here "build") `
    main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$iscc = @(
    (Get-Command iscc -ErrorAction SilentlyContinue).Source,
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 (ISCC.exe) not found" }
& $iscc (Join-Path $here "installer.iss") "/DAppVersion=$Version"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
# The app checks its download against this file before installing it (updater.py).
$setup = Join-Path $here "dist\BSM-AI-Setup.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
Set-Content -Path (Join-Path $here "dist\BSM-AI-Setup.exe.sha256") -Value "$hash  BSM-AI-Setup.exe" -Encoding ascii -NoNewline
Get-Item $setup, (Join-Path $here "dist\BSM-AI-Setup.exe.sha256") | Select-Object Name, Length

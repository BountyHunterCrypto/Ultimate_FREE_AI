# Mega AI installer for Windows (PowerShell). Downloads the one-file Mega AI and runs it.
# Copy-paste in PowerShell:
#   irm https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_windows.ps1 -OutFile "$env:TEMP\mega_install.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\mega_install.ps1"
$ErrorActionPreference = "Stop"
$base = "https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai"
$dir = Join-Path $env:USERPROFILE "MegaAI"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$dest = Join-Path $dir "mega_ai.py"
Write-Host "Downloading Mega AI to $dest ..."
Invoke-WebRequest -Uri "$base/mega_ai.py" -OutFile $dest -UseBasicParsing
$py = Get-Command python -ErrorAction SilentlyContinue
if ($py) {
    & $py.Source $dest @args
} else {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        & $launcher.Source -3 $dest @args
    } else {
        Write-Host "Python 3 is needed. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
        exit 1
    }
}

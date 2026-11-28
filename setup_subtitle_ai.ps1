$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $ProjectDir ".subtitle-ai-venv"
$Requirements = Join-Path $ProjectDir "requirements-subtitle-ai.txt"

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python Launcher (py.exe) was not found. Install Python 3.10 and enable the launcher."
}

& py -3.10 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.10 was not found. Install Python 3.10 before setting up subtitle AI."
}

if (-not (Test-Path (Join-Path $VenvDir "Scripts\python.exe"))) {
    & py -3.10 -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "Could not create the isolated subtitle AI environment." }
}

$Python = Join-Path $VenvDir "Scripts\python.exe"
& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip in the subtitle AI environment." }

& $Python -m pip install -r $Requirements
if ($LASTEXITCODE -ne 0) { throw "Could not install stable-ts. Check the network and try again." }

Write-Host "Subtitle AI is ready. Restart OpenKTV to enable Whisper transcription and lyric alignment." -ForegroundColor Green

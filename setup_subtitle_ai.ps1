$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $ProjectDir ".subtitle-ai-venv"
$Requirements = Join-Path $ProjectDir "requirements-subtitle-ai.txt"

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if (-not $PythonLauncher) {
    $Winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $Winget) {
        throw "Python 3.10 and winget are unavailable. Install Python 3.10 before enabling Subtitle AI."
    }
    Write-Host "Python Launcher was not found. Attempting to install Python 3.10..."
    & winget install --id Python.Python.3.10 --exact --scope user --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "Could not install Python 3.10. Check Windows permissions and network access." }
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}

& py -3.10 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.10 is not available. Restart Windows or install Python 3.10 before retrying."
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

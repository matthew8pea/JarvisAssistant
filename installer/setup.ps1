# Installs what Jarvis needs. Safe to run again to repair an install.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Install-WithWinget($id) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "winget is missing. Install 'App Installer' from the Microsoft Store, then run Repair Jarvis."
    }
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "Could not install $id." }
}

function Assert-Ok($step) { if ($LASTEXITCODE -ne 0) { throw "$step failed." } }

try {
    $python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    if (-not (Test-Path $python)) {
        Write-Host "Installing Python 3.12..."
        Install-WithWinget "Python.Python.3.12"
    }
    if (-not (Test-Path $python)) { $python = (py -3.12 -c "import sys; print(sys.executable)") }

    Write-Host "Installing packages..."
    if (-not (Test-Path "venv\Scripts\python.exe")) { & $python -m venv venv; Assert-Ok "Creating the environment" }
    & "venv\Scripts\python.exe" -m pip install --upgrade pip
    & "venv\Scripts\python.exe" -m pip install -r requirements.txt
    Assert-Ok "Installing packages"

    if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }
    if (-not (Test-Path "apps.json")) { Copy-Item "apps.example.json" "apps.json" }

    $ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    $found = Get-Command ollama -ErrorAction SilentlyContinue
    if ($found) { $ollama = $found.Source }
    if (-not (Test-Path $ollama)) {
        Write-Host "Installing Ollama..."
        Install-WithWinget "Ollama.Ollama"
        Start-Sleep -Seconds 5
    }
    $model = "llama3.2"
    $line = Select-String -Path ".env" -Pattern "^OLLAMA_MODEL=(.+)$" | Select-Object -First 1
    if ($line) { $model = $line.Matches[0].Groups[1].Value.Trim(" '`"") }
    Write-Host "Downloading the model $model..."
    & $ollama pull $model
    Assert-Ok "Downloading the model"
    Write-Host "Jarvis is ready."
}
catch {
    Write-Host "Setup did not finish: $_" -ForegroundColor Red
    Read-Host "Fix the problem, then use 'Repair Jarvis' in the Start menu. Press Enter to close"
    exit 1
}

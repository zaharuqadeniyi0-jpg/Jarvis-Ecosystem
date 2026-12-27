$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.11 -m venv .venv
}
& ".venv\Scripts\python.exe" -m pip install -e ".[test]"

$backend = Start-Process -FilePath (Join-Path $root ".venv\Scripts\python.exe") -ArgumentList "-m","uvicorn","jarvis_ecosystem.api:app","--host","127.0.0.1","--port","8765" -PassThru
try {
    Set-Location (Join-Path $root "frontend")
    npm install
    npm run tauri:dev
}
finally {
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id -Force }
}

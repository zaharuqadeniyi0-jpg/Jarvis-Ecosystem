$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.11 -m venv .venv
}
& ".venv\Scripts\python.exe" -m pip install -e ".[test]" pyinstaller
& ".venv\Scripts\pyinstaller.exe" --clean --noconfirm --onefile --name jarvis-api --collect-all fastapi --collect-all starlette --collect-all pydantic --collect-all uvicorn run_api.py

New-Item -ItemType Directory -Force "frontend\src-tauri\binaries" | Out-Null
Copy-Item "dist\jarvis-api.exe" "frontend\src-tauri\binaries\jarvis-api-x86_64-pc-windows-msvc.exe" -Force

Set-Location (Join-Path $root "frontend")
npm install
npm run tauri:dev

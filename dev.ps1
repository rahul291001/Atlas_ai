# Development mode: backend with auto-reload on :8000 and the Vite dev server on :5173.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$root\backend'; .\.venv\Scripts\python.exe -m atlas serve --reload"
Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$root\frontend'; npm run dev"
Start-Sleep -Seconds 4
Start-Process 'http://127.0.0.1:5173'

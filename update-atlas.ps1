# Rebuilds ATLAS from this folder, runs the backend tests, rebuilds the desktop
# installer, reinstalls silently and relaunches. Started from the tray menu.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $root 'data\update.log'
Start-Transcript -Path $log -Force | Out-Null
try {
    Start-Sleep -Seconds 3   # let the running app exit
    Push-Location (Join-Path $root 'backend')
    uv pip install --python .venv\Scripts\python.exe -e '.[dev]'
    .\.venv\Scripts\python.exe -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed - update cancelled, the installed version is unchanged.' }
    Pop-Location
    Push-Location (Join-Path $root 'frontend'); npm install; npm run build; Pop-Location
    Push-Location (Join-Path $root 'desktop'); npm install; npm run dist; Pop-Location
    $setup = Get-ChildItem (Join-Path $root 'desktop\dist') -Filter 'ATLAS Setup *.exe' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    Start-Process -FilePath $setup.FullName -ArgumentList '/S' -Wait
    Start-Process -FilePath (Join-Path $env:LOCALAPPDATA 'Programs\atlas-desktop\ATLAS.exe')
    Write-Host 'ATLAS updated.'
} catch {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show("ATLAS update failed: $($_.Exception.Message)`nSee $log", 'ATLAS') | Out-Null
    Start-Process -FilePath (Join-Path $env:LOCALAPPDATA 'Programs\atlas-desktop\ATLAS.exe')
} finally {
    Stop-Transcript | Out-Null
}

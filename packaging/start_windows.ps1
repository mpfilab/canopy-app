# Start the canopy app on Windows and keep it running; called by BASE\Start Canopy.bat.
#   powershell -NoProfile -ExecutionPolicy Bypass -File app\packaging\start_windows.ps1 [-Base DIR]
# When 更新 is pressed in the app, the app stops with exit code 75 and the new version waits in BASE\tools\update\src:
# this script runs its install script and starts the app again on the same port.
# PowerShell reads this whole file before it runs it, so the update may replace the file while the loop is running.
# This file is saved as UTF-8 with a byte-order mark so that Windows PowerShell 5.1 reads the Chinese text correctly.
param([string]$Base = "")
if (-not $Base) { $Base = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path }
Set-Location -LiteralPath $Base
$Py = Join-Path $Base "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) {
  Write-Host "找不到 $Py 。請重新執行安裝檔 install_windows.bat。"
  exit 1
}
$env:CANOPY_UPDATER = "1"
Write-Host "Canopy 徒長分析：啟動中，瀏覽器會自動開啟。使用期間請不要關閉這個視窗；關閉視窗即停止。"
$extra = @("--open")
while ($true) {
  & $Py -X utf8 (Join-Path $Base "app\launch.py") --data (Join-Path $Base "data") @extra
  $code = $LASTEXITCODE
  if ($code -ne 75) { exit $code }
  $work = Join-Path $Base "tools\update"
  $port = "8710"
  $portFile = Join-Path $work "port"
  if (Test-Path -LiteralPath $portFile) { $port = (Get-Content -LiteralPath $portFile -Raw).Trim() }
  Write-Host ""
  Write-Host "Canopy：安裝新版中，請不要關閉這個視窗 ..."
  & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $work "src\packaging\install_windows.ps1") -Base $Base
  if ($LASTEXITCODE -eq 0) {
    Write-Host "Canopy：新版已裝好，重新啟動中。瀏覽器裡的頁面會自己重新整理。"
  } else {
    Write-Host "Canopy：更新沒有完成，改用原來的版本啟動。請把上面的文字複製下來，傳給實驗室。"
  }
  if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
  $extra = @("--after-update", $port)
}

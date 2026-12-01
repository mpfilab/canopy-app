# Install or update the canopy app for one person on Windows 10 / 11 (Windows PowerShell 5.1 or newer).
#   powershell -NoProfile -ExecutionPolicy Bypass -File packaging\install_windows.ps1 [-Base DIR] [-OpenFolder]
# or double-click install_windows.bat in the folder above. Run from a copy of the app (a GitHub download or a git
# clone); that folder is copied and left as it is. Everything this script writes or downloads stays in BASE:
#   BASE\app     the program (replaced on update)      BASE\data   experiments and photos (never touched here)
#   BASE\venv    Python 3.11 + the pinned packages     BASE\tools  uv, its Python and its download cache
#   BASE\Start Canopy.bat   double-click to start (written by this script; it runs packaging\start_windows.ps1)
# BASE is %USERPROFILE%\CanopyApp, or C:\CanopyApp when the profile path has non-ASCII characters (OpenCV on Windows
# cannot read or write image files under such a path). To update: run again from the newer copy. To remove: delete BASE.
# Lines starting with @@ mark progress, success and failure (the same markers as install_unix.sh).
# This file is saved as UTF-8 with a byte-order mark so that Windows PowerShell 5.1 reads the Chinese text correctly.
param([string]$Base = "", [switch]$OpenFolder)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # Invoke-WebRequest is many times slower with its progress bar

function Step($n, $text) { Write-Host "@@STEP $n $text" }
function Fail($msg) { Write-Host "@@FAIL $msg"; exit 1 }

$Src = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
if (-not (Test-Path -LiteralPath (Join-Path $Src "launch.py")) -or -not (Test-Path -LiteralPath (Join-Path $Src "requirements.txt"))) {
  Fail "這不是完整的 app 資料夾：$Src"
}
if (-not $Base) {
  $Base = Join-Path $env:USERPROFILE "CanopyApp"
  if ($Base -match '[^\x00-\x7F]') {
    $Base = Join-Path $env:SystemDrive "CanopyApp"
    Write-Host "使用者資料夾的路徑含有非英文字元，改裝在 $Base"
  }
}
if ($Base -match '[^\x00-\x7F]') { Fail "安裝位置的路徑不能有非英文字元：$Base" }
foreach ($d in @("tools", "data", "logs")) { New-Item -ItemType Directory -Force -Path (Join-Path $Base $d) | Out-Null }
$Base = (Resolve-Path -LiteralPath $Base).Path
$Tools = Join-Path $Base "tools"
$env:UV_CACHE_DIR = Join-Path $Tools "uv-cache"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Tools "python"

# ---- 1. uv (one program that fetches Python and the packages) ----
Step "1/5" "準備安裝工具 uv"
function Find-Uv {
  $candidates = @($env:CANOPY_UV, (Join-Path $Tools "uv.exe"), (Join-Path $env:USERPROFILE ".local\bin\uv.exe"),
                  (Join-Path $env:USERPROFILE ".cargo\bin\uv.exe"))
  foreach ($p in $candidates) { if ($p -and (Test-Path -LiteralPath $p -PathType Leaf)) { return $p } }
  $cmd = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) { return $cmd.Source }
  return $null
}
$Uv = Find-Uv
if (-not $Uv) {
  # the x86-64 build is used on every Windows computer (on ARM it runs under emulation: the image packages have no ARM build)
  $url = "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip"
  $zip = Join-Path $Tools "uv.zip"
  $tmp = Join-Path $Tools "uv-unpack"
  Write-Host "downloading uv from $url into $Tools"
  try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
    $exe = Get-ChildItem -LiteralPath $tmp -Recurse -Filter "uv.exe" | Select-Object -First 1
    if (-not $exe) { throw "uv.exe is not in the downloaded archive" }
    Copy-Item -LiteralPath $exe.FullName -Destination (Join-Path $Tools "uv.exe") -Force
    Remove-Item -LiteralPath $tmp -Recurse -Force
    Remove-Item -LiteralPath $zip -Force
  } catch {
    Write-Host $_.Exception.Message
    Fail "uv 下載或安裝失敗（請檢查網路後再試）"
  }
  $Uv = Find-Uv
  if (-not $Uv) { Fail "uv 裝完後找不到執行檔" }
}
$uvVersion = & $Uv --version
Write-Host "uv: $Uv  ($uvVersion)"

# ---- 2. Python 3.11 in its own environment ----
Step "2/5" "準備 Python 3.11"
$Venv = Join-Path $Base "venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$havePython = $false
if (Test-Path -LiteralPath $Py -PathType Leaf) {
  & $Py -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 11))"
  $havePython = ($LASTEXITCODE -eq 0)
}
if (-not $havePython) {
  if (Test-Path -LiteralPath $Venv) { Remove-Item -LiteralPath $Venv -Recurse -Force }
  # CANOPY_PYTHON: a Python 3.11 already on this computer to build on; otherwise uv downloads its own 3.11
  $pythonRequest = "3.11"
  if ($env:CANOPY_PYTHON) { $pythonRequest = $env:CANOPY_PYTHON }
  & $Uv venv --python $pythonRequest $Venv
  if ($LASTEXITCODE -ne 0) { Fail "無法建立 Python 3.11 環境" }
}
$pyVersion = & $Py -V
Write-Host "python: $pyVersion"

# ---- 3. packages, the versions the lab server runs ----
Step "3/5" "安裝套件（第一次約 1 GB，需要幾分鐘）"
$Req = Join-Path $Src "requirements.txt"
$Lock = Join-Path $Src "requirements.lock.txt"
$reqSha = (Get-FileHash -LiteralPath $Req -Algorithm SHA256).Hash + (Get-FileHash -LiteralPath $Lock -Algorithm SHA256).Hash
$shaFile = Join-Path $Venv ".requirements_sha"
$pinsFile = Join-Path $Venv ".pins"
$installedSha = ""
if (Test-Path -LiteralPath $shaFile) { $installedSha = (Get-Content -LiteralPath $shaFile -Raw).Trim() }
if ($installedSha -ne $reqSha) {
  $pins = "full"
  & $Uv pip install --python $Py -r $Req -c $Lock
  if ($LASTEXITCODE -ne 0) {
    # explicit fallback: a helper package pinned on the Linux server may have no build for Windows.
    # The packages that decide the numbers (numpy, opencv, scipy, pandas, scikit-image, scikit-learn, plantcv) stay pinned.
    Write-Host "the full lock could not be installed on this system; retrying with the direct pins of requirements.txt only"
    $pins = "direct"
    & $Uv pip install --python $Py -r $Req
    if ($LASTEXITCODE -ne 0) { Fail "套件安裝失敗（請檢查網路後再試）" }
  }
  Set-Content -LiteralPath $shaFile -Value $reqSha -Encoding ASCII
  Set-Content -LiteralPath $pinsFile -Value $pins -Encoding ASCII
} else {
  Write-Host "packages already match requirements.txt"
}

# ---- 4. put the program in place (the previous copy is kept until the new one is in) ----
Step "4/5" "放入程式"
$App = Join-Path $Base "app"
if ($Src -ne $App) {
  if ($Src -eq (Join-Path $Base "app.new")) {
    $New = $Src                                   # an unpacked bundle: use it as it is
  } else {
    # a download or a clone: copy the program only (never data, logs, .git, node_modules) and leave the source alone
    $New = Join-Path $Base "app.copy"
    if (Test-Path -LiteralPath $New) { Remove-Item -LiteralPath $New -Recurse -Force }
    New-Item -ItemType Directory -Force -Path (Join-Path $New "frontend") | Out-Null
    foreach ($item in @("backend", "packaging", "launch.py", "requirements.txt", "requirements.lock.txt", "README.md", "USER_GUIDE.md", "INSTALL.md")) {
      $p = Join-Path $Src $item
      if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $New -Recurse -Force }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Src "frontend\dist\index.html"))) { Fail "找不到 frontend\dist（下載的資料夾不完整）" }
    Copy-Item -LiteralPath (Join-Path $Src "frontend\dist") -Destination (Join-Path $New "frontend") -Recurse -Force
  }
  $Old = Join-Path $Base "app.old"
  try {
    if (Test-Path -LiteralPath $Old) { Remove-Item -LiteralPath $Old -Recurse -Force }
    if (Test-Path -LiteralPath $App) { Rename-Item -LiteralPath $App -NewName "app.old" }
    Rename-Item -LiteralPath $New -NewName "app"
    if (Test-Path -LiteralPath $Old) { Remove-Item -LiteralPath $Old -Recurse -Force }
  } catch {
    Write-Host $_.Exception.Message
    Fail "無法換上新版程式。如果 Canopy 正在執行，請先關閉它的視窗再重新安裝。"
  }
}
# a file to double-click (plain ASCII, so cmd.exe reads it on any system code page). It only calls
# app\packaging\start_windows.ps1, which holds the start-and-update loop. It is written only when its text differs:
# during an update from inside the app this .bat is still running, and cmd.exe reads a .bat line by line from disk.
$startLines = @(
  '@echo off',
  'title Canopy',
  'cd /d "%~dp0"',
  'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\packaging\start_windows.ps1"',
  'if errorlevel 1 pause'
)
$startFile = Join-Path $Base "Start Canopy.bat"
$startText = ($startLines -join "`r`n") + "`r`n"
$haveStart = ""
if (Test-Path -LiteralPath $startFile) { $haveStart = [IO.File]::ReadAllText($startFile, [Text.Encoding]::ASCII) }
if ($haveStart -ne $startText) { [IO.File]::WriteAllText($startFile, $startText, [Text.Encoding]::ASCII) }

# ---- 5. check that it imports, and record what was installed ----
Step "5/5" "檢查"
$env:PYTHONUTF8 = "1"
& $Py (Join-Path $App "packaging\record_install.py") $Base
if ($LASTEXITCODE -ne 0) { Fail "程式無法載入（見上方訊息）" }
Write-Host "@@DONE"
if ($OpenFolder) {
  Write-Host ""
  Write-Host "安裝完成。請在剛打開的資料夾（$Base）裡點兩下「Start Canopy」啟動。"
  Start-Process explorer.exe -ArgumentList $Base
}

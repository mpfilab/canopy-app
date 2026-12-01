#!/bin/sh
# Install or update the canopy app for one person on macOS (or Linux).
#   sh packaging/install_unix.sh [BASE]          BASE defaults to ~/CanopyApp
# Run from a copy of the app (this file's parent folder): a GitHub download, a git clone, or the folder the desktop
# launcher unpacked. The source folder is copied and left as it is, except when it is BASE/app.new (the launcher's
# unpacked bundle), which is moved. Everything this script writes or downloads stays in BASE:
#   BASE/app     the program (replaced on update)      BASE/data   experiments and photos (never touched here)
#   BASE/venv    Python 3.11 + the pinned packages     BASE/tools  uv, its Python and its download cache
#   BASE/Start Canopy.command   double-click to start (written by this script)
# To update: run this script again from the newer copy. To remove the app: delete BASE.
# Lines starting with @@ are read by the desktop launcher (progress, success, failure).
set -eu
PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"; export PATH
BASE="${1:-$HOME/CanopyApp}"
SRC="$(cd "$(dirname "$0")/.." && pwd -P)"
BUNDLE_SHA="${CANOPY_BUNDLE_SHA:-}"

step() { echo "@@STEP $1 $2"; }
fail() { echo "@@FAIL $1"; exit 1; }
sha() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 | cut -d' ' -f1; else sha256sum | cut -d' ' -f1; fi; }

[ -f "$SRC/launch.py" ] && [ -f "$SRC/requirements.txt" ] || fail "這不是完整的 app 資料夾：$SRC"
mkdir -p "$BASE/tools" "$BASE/data" "$BASE/logs"
BASE="$(cd "$BASE" && pwd -P)"                    # physical path, so the comparison with SRC below is exact
UV_CACHE_DIR="$BASE/tools/uv-cache"; UV_PYTHON_INSTALL_DIR="$BASE/tools/python"; export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR

# ---- 1. uv (one program that fetches Python and the packages) ----
step 1/5 "準備安裝工具 uv"
find_uv() {
  for p in "${CANOPY_UV:-}" "$BASE/tools/uv" "$BASE/tools/bin/uv" "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.cargo/bin/uv"; do
    if [ -n "$p" ] && [ -x "$p" ]; then echo "$p"; return 0; fi
  done
  command -v uv 2>/dev/null
}
UV="$(find_uv || true)"
if [ -z "$UV" ]; then
  command -v curl >/dev/null 2>&1 || fail "找不到 curl，無法下載 uv"
  echo "downloading uv from https://astral.sh/uv/install.sh into $BASE/tools"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$BASE/tools" UV_UNMANAGED_INSTALL="$BASE/tools" UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh \
    || fail "uv 下載或安裝失敗（請檢查網路後再試）"
  UV="$(find_uv || true)"
  [ -n "$UV" ] || fail "uv 裝完後找不到執行檔"
fi
echo "uv: $UV  ($("$UV" --version 2>&1 | head -1))"

# ---- 2. Python 3.11 in its own environment ----
step 2/5 "準備 Python 3.11"
PY="$BASE/venv/bin/python"
if [ ! -x "$PY" ] || ! "$PY" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 11))' 2>/dev/null; then
  rm -rf "$BASE/venv"
  # CANOPY_PYTHON: a Python 3.11 already on this computer to build on; otherwise uv downloads its own 3.11
  "$UV" venv --python "${CANOPY_PYTHON:-3.11}" "$BASE/venv" || fail "無法建立 Python 3.11 環境"
fi
echo "python: $("$PY" -V 2>&1)"

# ---- 3. packages, the versions the lab server runs ----
step 3/5 "安裝套件（第一次約 1 GB，需要幾分鐘）"
REQ_SHA="$(cat "$SRC/requirements.txt" "$SRC/requirements.lock.txt" | sha)"
if [ "$(cat "$BASE/venv/.requirements_sha" 2>/dev/null || true)" != "$REQ_SHA" ]; then
  PINS=full
  if ! "$UV" pip install --python "$PY" -r "$SRC/requirements.txt" -c "$SRC/requirements.lock.txt"; then
    # explicit fallback: a helper package pinned on the Linux server may have no build for this system.
    # The packages that decide the numbers (numpy, opencv, scipy, pandas, scikit-image, scikit-learn, plantcv) stay pinned.
    echo "the full lock could not be installed on this system; retrying with the direct pins of requirements.txt only"
    PINS=direct
    "$UV" pip install --python "$PY" -r "$SRC/requirements.txt" || fail "套件安裝失敗（請檢查網路後再試）"
  fi
  echo "$REQ_SHA" > "$BASE/venv/.requirements_sha"
  echo "$PINS" > "$BASE/venv/.pins"
else
  echo "packages already match requirements.txt"
fi

# ---- 4. put the program in place (the previous copy is kept until the new one is in) ----
step 4/5 "放入程式"
if [ "$SRC" != "$BASE/app" ]; then
  if [ "$SRC" = "$BASE/app.new" ]; then
    NEW="$SRC"                                   # the launcher's unpacked bundle: use it as it is
  else
    # a download or a clone: copy the program only (never data/, logs/, .git, node_modules) and leave the source alone
    NEW="$BASE/app.copy"
    rm -rf "$NEW"; mkdir -p "$NEW/frontend"
    for item in backend packaging launch.py requirements.txt requirements.lock.txt README.md USER_GUIDE.md INSTALL.md; do
      if [ -e "$SRC/$item" ]; then cp -R "$SRC/$item" "$NEW/"; fi
    done
    [ -f "$SRC/frontend/dist/index.html" ] || fail "找不到 frontend/dist（下載的資料夾不完整）"
    cp -R "$SRC/frontend/dist" "$NEW/frontend/"
  fi
  rm -rf "$BASE/app.old"
  if [ -d "$BASE/app" ]; then mv "$BASE/app" "$BASE/app.old"; fi
  mv "$NEW" "$BASE/app"
  rm -rf "$BASE/app.old"
fi
# a file to double-click; written here, so macOS does not treat it as a download. Written to a new file and renamed,
# because during an update from inside the app the old start file is the script that is running this one.
START="$BASE/Start Canopy.command"
cat > "$START.new" <<'STARTEOF'
#!/bin/sh
# Start the canopy app; the browser opens when it is ready. Close this window to stop it.
# When 更新 is pressed in the app, the app stops with exit code 75 and the new version waits in tools/update/src:
# this script runs its install script and starts the app again on the same port.
main() {
  cd "$(dirname "$0")" || exit 1
  echo "Canopy 徒長分析：啟動中，瀏覽器會自動開啟。使用期間請不要關閉這個視窗；關閉視窗即停止。"
  set -- --open
  while :; do
    CANOPY_UPDATER=1 ./venv/bin/python app/launch.py --data ./data "$@"
    code=$?
    [ "$code" -eq 75 ] || exit "$code"
    port="$(cat tools/update/port 2>/dev/null || echo 8710)"
    echo
    echo "Canopy：安裝新版中，請不要關閉這個視窗 ..."
    if sh tools/update/src/packaging/install_unix.sh "$(pwd -P)"; then
      echo "Canopy：新版已裝好，重新啟動中。瀏覽器裡的頁面會自己重新整理。"
    else
      echo "Canopy：更新沒有完成，改用原來的版本啟動。請把上面的文字複製下來，傳給實驗室。"
    fi
    rm -rf tools/update
    set -- --after-update "$port"
  done
}
main; exit
STARTEOF
chmod +x "$START.new"
mv -f "$START.new" "$START"

# ---- 5. check that it imports, and record what was installed ----
step 5/5 "檢查"
CANOPY_BUNDLE_SHA="$BUNDLE_SHA" PYTHONUTF8=1 "$PY" "$BASE/app/packaging/record_install.py" "$BASE" || fail "程式無法載入（見上方訊息）"
echo "@@DONE"

#!/bin/sh
# Double-click to install or update the canopy app on a Mac. Everything goes into ~/CanopyApp.
# If macOS refuses to open this file, use Terminal instead (see INSTALL.md): type "sh ", drag this file in, press Return.
cd "$(dirname "$0")" || exit 1
sh packaging/install_unix.sh
rc=$?
echo
if [ "$rc" -eq 0 ]; then
  echo "安裝完成。請在 CanopyApp 資料夾（在你的家目錄）裡點兩下「Start Canopy.command」啟動。"
  if command -v open >/dev/null 2>&1; then open "$HOME/CanopyApp" 2>/dev/null || true; fi
else
  echo "安裝沒有完成。請把上面的文字複製下來，傳給實驗室。"
fi
printf "按 Return 關閉這個視窗 "
read _ || true

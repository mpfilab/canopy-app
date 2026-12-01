# 在自己的電腦安裝 Canopy 徒長分析

給連不到 4070 的同學。裝好之後程式在你自己的電腦上跑，照片和結果也只存在你的電腦裡。

- 狀態（2026-12-01）：**provisional**。安裝流程在 Linux 上實跑通過；Mac 的點兩下安裝與 Windows 版都還沒在真機上測過。
  遇到問題請把視窗裡的文字整段複製給實驗室。
- 需要：網路（第一次安裝要下載約 1 GB）、約 2 GB 磁碟空間。不需要先裝 Python、不需要 Claude、不需要管理員權限。
- 分析用的套件版本和 4070 上完全相同，所以同一張照片算出來的數字應該一樣（「自我檢查」見最後一節）。

## 1. 下載

到 <https://github.com/mpfilab/canopy-app>，按綠色的 **Code** → **Download ZIP**，然後把 ZIP 解壓縮。
會得到一個 `canopy-app-main` 資料夾，裡面有 `install_mac.command`、`install_windows.bat` 等檔案。

## 2. 安裝

### Mac

1. 打開「終端機」（Terminal）。
2. 輸入 `sh ` （sh 後面有一個空格），把資料夾裡的 `install_mac.command` 拖進終端機視窗，按 Return。
3. 等它跑完五個步驟（第一次要幾分鐘），看到「安裝完成」。

也可以直接點兩下 `install_mac.command`，但 macOS 可能會因為它是下載來的檔案而擋下來；被擋就用上面終端機的方法。

### Windows

1. 先把 ZIP **解壓縮**（在 ZIP 上按右鍵 → 解壓縮全部），不要直接在 ZIP 裡面點。
2. 點兩下 `install_windows.bat`。
3. Windows 可能會跳出「已保護您的電腦」的藍色視窗：按「其他資訊」→「仍要執行」。
4. 等它跑完五個步驟，看到「安裝完成」。

如果你的 Windows 使用者名稱是中文，程式會改裝在 `C:\CanopyApp`（影像套件 OpenCV 在 Windows 上不能讀寫中文路徑底下的檔案）。

## 3. 啟動

安裝完會打開 `CanopyApp` 資料夾（Mac 在家目錄，Windows 在使用者資料夾或 `C:\`）：

- Mac：點兩下 `Start Canopy.command`
- Windows：點兩下 `Start Canopy.bat`

瀏覽器會自動打開分析頁面（網址是 `http://127.0.0.1:8710`，只有你自己的電腦連得到）。
**使用期間那個黑色視窗要開著**，關掉它程式就停止。操作方式見 `USER_GUIDE.md`。

和 4070 版不同的地方：自己的電腦上沒有溫室影像資料庫，所以「從資料庫」這個來源會顯示無法使用，照片要自己上傳。

## 4. 更新

**v0.13 起：在 app 裡按一下就好。**

1. 照第 3 步用 `Start Canopy` 啟動。有新版時，頁面最上面會出現「有新版 v…」。
2. 按「更新」。app 會自己下載、安裝、重新啟動，頁面會自己重新整理（通常不到一分鐘）。
3. 更新期間不要關掉那個黑色視窗。

- 你的實驗和照片在 `CanopyApp/data`，更新不會動到。
- app 每小時最多向 GitHub 查一次；想馬上查，按標題旁邊的「檢查更新」。
- 更新沒有成功時，原來的版本會照常啟動，頁面會告訴你；把黑色視窗裡的文字傳給實驗室。
- 正在上傳或切株時先不要更新，等它做完。

**v0.12 或更早裝的**：那時還沒有這個按鈕，要先用下面的方法更新一次，之後就可以用按的。

**備用方法（任何版本都可以）**：先關掉 Canopy 視窗，重新下載 ZIP，再做一次第 2 步。套件沒有變的話不會重新下載。

## 5. 資料放在哪裡、怎麼移除

```
CanopyApp/
  app/    程式（更新時整個換掉）
  data/   你的實驗、照片、結果 ← 要備份或分享就是這個資料夾
  venv/   Python 與套件
  tools/  安裝工具與下載快取
```

要和別人分享資料，請用實驗室的 Synology Drive，不要放到 GitHub。
要移除：刪掉整個 `CanopyApp` 資料夾（要留資料就先把 `data` 搬走）。

## 6. 自我檢查（確認算出來的數字和 4070 一樣）

Mac，在終端機：

```
cd ~/CanopyApp/app/backend && ../../venv/bin/python -m pytest tests -q -p no:cacheprovider
```

Windows，在命令提示字元（裝在 `C:\CanopyApp` 的話把第一行的路徑換掉）：

```
cd /d %USERPROFILE%\CanopyApp\app\backend
..\..\venv\Scripts\python.exe -X utf8 -m pytest tests -q -p no:cacheprovider
```

最後一行應該是 `… passed, 2 skipped`，沒有 `failed`：表示這台電腦通過了和 4070 相同的那組檢查（用固定的測試照片比對預期數值）。
被略過的 2 項用到的影像沒有放在公開的 repo，只在實驗室主機上執行。

## 遇到問題

- **安裝停在步驟 1 或 3**：多半是網路。確認連得到網路後重跑一次，已下載的部分不會重來。
- **啟動後瀏覽器沒有自動打開**：自己在瀏覽器輸入黑色視窗裡 `CANOPY_URL=` 後面的網址。
- **其他**：把視窗裡的文字整段複製下來，連同你的系統（Mac 或 Windows、版本）傳給實驗室。

# Canopy 徒長分析（Canopy Elongation）

從上方拍攝的植株照片，量出冠層的面積、形狀與徒長相關的數值，分組比較並輸出 Excel。
由 MPFI 實驗室開發，後端是 Python（FastAPI、PlantCV、OpenCV），前端是 React。目前版本 v0.14.0。裝在自己電腦上的版本可以在頁面裡一鍵更新（見 `INSTALL.md` 第 4 節）。

狀態：**provisional**。數值的算法都寫在程式與說明裡，可以逐項核對，但還沒有經過實驗室的正式驗證流程；
在自己電腦上安裝的方式（特別是 Windows）還在試用階段。

## 可以做什麼

- **單株照片**：去背的單株影像（或有顏色對比的照片）→ 面積與形狀的各項數值；黏在一起的鄰株葉片會被排除並標示。
- **整張照片切株**：一張照片有好幾株時，先切成單株再量；可以手動加減中心點、調整編號。
- **整盤模式**：一盤多株的上方照，一次量出每一株。
- **比例尺校正**：用照片裡的尺把像素換算成公分，並說明換算在哪些情況下不準。
- **分組與統計**：依檔名或資料夾自動分組（整張照片的處理從資料夾名稱讀，一個資料夾有好幾個處理時照株數分開）；單因子 ANOVA、Tukey、Dunnett 與顯著性字母；結果與每個數值的算法一起輸出成 Excel。

## 安裝與使用

- **在自己的電腦安裝（Mac / Windows）**：見 [INSTALL.md](INSTALL.md)。不需要先裝 Python。
- **操作說明**：見 [USER_GUIDE.md](USER_GUIDE.md)；app 右上角的「說明 Guide」是同一份內容。
- **實驗室成員**：主機上已經有一份在運作，網址請問實驗室。

裝在自己電腦上的版本，程式在你的電腦上執行，照片和結果存在你自己的電腦（`CanopyApp/data`）。

## 給開發者

```
backend/     FastAPI 與分析程式；backend/tests 是驗收測試（pytest）
frontend/    React（Vite）；frontend/dist 是建好的頁面，所以安裝時不需要 Node
packaging/   安裝腳本與打包工具（見 packaging/README.md）
launch.py    在本機啟動（只開在 127.0.0.1）
run.sh       實驗室主機上的啟動腳本
```

套件版本固定在 `requirements.txt`（Python 3.11），讓每台電腦算出來的數字一致。

## 測試影像

`backend/tests/fixtures` 的來源與授權見該資料夾的 [README](backend/tests/fixtures/README.md)。
其中 `tray_arabidopsis.jpg` 來自 Donald Danforth Plant Science Center 的 PlantCV 教學（CC BY 4.0）。
有兩項測試用到的影像沒有放在這個 repo，執行測試時會顯示為 skipped。

## 授權

尚未指定授權條款；需要使用或修改請先聯絡實驗室。

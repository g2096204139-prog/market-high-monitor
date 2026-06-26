# Market High Monitor

獨立本機 web GUI，用來監控台灣與主要國際市場距離歷史盤中高點的位置。

## 功能

- 啟動後先讀本機快取，再背景自動更新第三方市場資料。
- 顯示最新可用交易日、是否等於本地今天/市場今天、最新收盤、歷史盤中高點、高點日與距高點百分比。
- 更新資料會寫入 CSV 快取、raw response 與 `update_manifest_*.json`。
- 不安裝任何套件，只使用 Python 標準函式庫。

## 啟動

```powershell
python -B scripts\market_monitor_web_gui.py
```

若只想離線檢查快取與設定：

```powershell
python -B scripts\market_monitor_web_gui.py --check
```

若啟動時不要自動更新：

```powershell
python -B scripts\market_monitor_web_gui.py --no-auto-update
```

## 資料來源

全球指數使用第三方資料來源，預設 Yahoo Finance chart JSON，Stooq CSV 作為部分市場 fallback。第三方資料可能延遲或暫時不可用，GUI 會顯示來源、最新可用日期與狀態。

## Android APK 分支

`android-app/` 是 Android APK 實驗分支骨架，採 Chaquopy + Android WebView：

- APK 內嵌 Python，手機自己啟動 `127.0.0.1` 本機 server。
- WebView 只載入 localhost，不開放同 Wi-Fi 連線。
- APK 內附 daily CSV 種子資料；第一次啟動會複製到 app internal storage，之後更新資料只寫 internal storage。
- `android-app/app/src/main/python/` 是給 Chaquopy 打包的 Python/前端/種子資料快照；若修改根目錄的 `scripts/`、`assets/`、`config/` 或 daily CSV，需同步更新該快照。
- 第一次 Android build 可能下載 Gradle / Android / Chaquopy 相依套件，執行前需再次確認。

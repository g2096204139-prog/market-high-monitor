# Market High Monitor Handoff

最後更新：2026-06-27

## 目前狀態

- Windows 基線工作區：`C:\Users\User\Documents\Switch ETF`，分支 `master`，HEAD `bc402dd`。
- Android APK 工作區：`C:\Users\User\Documents\Switch ETF-Android-APK`，分支 `codex/market-high-monitor-android-apk`。
- Android 版採 Chaquopy + WebView，手機自己啟動 `127.0.0.1:8791` Python server，WebView 載入 localhost。
- APK 已 build 成功並可安裝到 Android 手機，debug APK 路徑：
  `C:\Users\User\Documents\Switch ETF-Android-APK\Market-High-Monitor\android-app\app\build\outputs\apk\debug\app-debug.apk`
- APK SHA256：
  `76BD557726187BF4FF60B7037BDB2C12912255718A64C7CE8314F117D0547725`

## 實機驗證

- 裝置：`HQ65AA1CF1`，型號 `XQ-FE72`。
- 安裝結果：`adb install -r ...app-debug.apk` 回報 `Success`。
- package：`com.example.markethighmonitor`，`versionName=0.1.0`，`versionCode=1`。
- 前景 Activity 已確認為 `com.example.markethighmonitor/.MainActivity`。
- App 行程已確認存在，WebView 顯示「市場高點監控」。
- 截圖驗證繁中/CJK 顯示正常，台灣加權、標普 500、Nasdaq 卡片在手機版未見明顯重疊。
- 截圖暫存於：
  - `C:\tmp\market-high-monitor-android-screenshot.png`
  - `C:\tmp\market-high-monitor-android-screenshot-table.png`
  - `C:\tmp\market-high-monitor-android-screenshot-lower.png`
  - `C:\tmp\market-high-monitor-android-screenshot-lower2.png`
- logcat 關鍵字檢查未找到 Python traceback、AndroidRuntime crash、WebView `net::ERR`、cleartext 阻擋、連線拒絕、唯讀目錄寫入錯誤。
- 已確認 server 監聽 `127.0.0.1:8791`，不開放同 Wi-Fi。

## Android 資料與更新行為

- 手機本機快取位置：
  `/data/user/0/com.example.markethighmonitor/files/market-monitor-data/...`
- APK 內建種子資料在 Chaquopy assets 內；啟動後可寫資料只寫入 App internal storage。
- 目前每次真正關掉再打開 App，都會再次自動更新。原因是 Android 入口呼叫：
  `start_android_server(..., true)`。
- 因此「更新中」不代表手機本機缺資料；它代表啟動後正在重新連線下載/刷新資料。
- 目前「更新」會連線第三方來源、抓資料、寫 raw JSON、重寫 CSV、產生新的 `update_manifest_*.json`。

## 重要已知問題

- Yahoo Finance chart API 雖然請求 `interval=1d&range=max`，但部分市場 raw JSON metadata 顯示 `dataGranularity: 3mo`。
- 例如 S&P 500 從 `1984-12-01` 到 `2026-06-26` 只有 168 筆，這不是每日資料。
- 因此目前多個 `high` 日期可能代表 3 個月區間的 high，不是精確每日盤中高點日期。
- 在修正資料層前，距高點百分比可作為功能展示，不宜當正式精準數字。

## 建議下一步

1. 資料層修正：若 provider 回傳 `dataGranularity` 不是 `1d`，應標示 `unconfirmed` 或改用每日資料分段下載。
2. Android 更新策略修正：啟動時先顯示手機本機快取，但只有在無快取、跨交易日、或超過指定時間門檻時才自動下載。
3. 手動「更新資料」保留強制下載行為。
4. 補 `favicon.ico` 或調整前端，消除非功能性 `favicon.ico 404` log。
5. 修正後重新跑 Windows 單元測試、Android build、實機安裝與截圖/logcat 驗證。

## 目前限制

- 尚未完成飛航模式、來源失敗、重開機後、完整逐筆 14 市場截圖驗證。
- 目前 repo 沒有 remote；無法 push，除非先提供或設定 remote URL。
- 不要在 `C:\Users\User\Documents\Switch ETF` 的 `master` 工作區做 Android 後續開發；Android 後續應使用 `C:\Users\User\Documents\Switch ETF-Android-APK`。

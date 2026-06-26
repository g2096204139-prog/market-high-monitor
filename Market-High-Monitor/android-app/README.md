# Android APK

這個資料夾是 Market High Monitor 的 Android APK 分支骨架。

## 設計

- Kotlin Activity 啟動 Chaquopy 內嵌 Python。
- Python 在手機本機啟動 `127.0.0.1` server。
- Android WebView 載入 `http://127.0.0.1:<port>/`。
- daily CSV 種子資料包在 APK 內；第一次啟動時複製到 app internal storage，之後 cache、raw response、manifest 都只寫 internal storage。
- server 不綁 `0.0.0.0`，不開放同 Wi-Fi 連線。

## Build 注意

第一次 build 可能會下載 Android Gradle Plugin、Kotlin plugin、Chaquopy plugin 與 Gradle 相依套件。依專案規則，執行 `assembleDebug` 前需再次取得明確同意。

建議用 Android Studio 開啟 `android-app`，或在有 Gradle/JDK 的環境中執行：

```powershell
.\gradlew.bat :app:assembleDebug
```

## 目前驗證狀態

- debug APK 已成功 build，產物在 `app\build\outputs\apk\debug\app-debug.apk`。
- APK 已在實機 `XQ-FE72` 安裝並啟動成功。
- WebView 已確認載入手機本機 `127.0.0.1:8791` server，畫面顯示 14 個市場。
- 手機截圖確認繁中/CJK 顯示正常，主要市場卡片未見明顯重疊。
- logcat 未找到 Python traceback、AndroidRuntime crash、WebView `net::ERR`、cleartext 阻擋、連線拒絕或唯讀目錄寫入錯誤。

## 已知注意事項

- 目前每次 App 重新啟動都會自動線上更新；這符合「離線優先＋啟動即線上更新」的初版設計，但手機版後續建議改成「需要時才更新」。
- Yahoo Finance 在 `range=max&interval=1d` 下可能回傳 `dataGranularity: 3mo`，因此部分歷史高點日期不是精確每日盤中高點；修正前不宜把距高點百分比當正式精準數字。
- 詳細交接與下一步見 `..\HANDOFF.md`。

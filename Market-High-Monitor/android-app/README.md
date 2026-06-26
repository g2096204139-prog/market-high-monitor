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
gradle :app:assembleDebug
```

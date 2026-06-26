# Market High Monitor Windows Handoff

最後更新：2026-06-27

## 目前狀態

- 專案名稱：`Market-High-Monitor`。
- Windows 版工作區：`C:\Users\User\Documents\Switch ETF`。
- Windows 版專案路徑：`C:\Users\User\Documents\Switch ETF\Market-High-Monitor`。
- 分支：`master`。
- Windows 基線 HEAD：`bc402dd`，commit message：`新增獨立市場高點監控 GUI Windows 基線`。
- remote：`https://github.com/g2096204139-prog/market-high-monitor.git`。
- Android APK 專用 worktree 是另一個資料夾：`C:\Users\User\Documents\Switch ETF-Android-APK`，不要在該資料夾修改 Windows 版。

## 功能摘要

- 這是 stdlib-only Python 本機 web GUI，不需要安裝新套件。
- GUI 用來監控台灣與主要國際市場距離歷史盤中高點的位置。
- 啟動流程是離線優先：先讀快取顯示畫面，再背景自動更新第三方市場資料。
- 支援 14 個市場：TAIEX、S&P 500、Nasdaq、Dow、Nikkei 225、KOSPI、Hang Seng、Shanghai Composite、Shenzhen Component、DAX、FTSE 100、CAC 40、Nifty 50、ASX 200。
- 主要輸出欄位包含最新可用日期、是否為本地今天/市場今天、最新收盤、歷史盤中高點、高點日、距高點百分比、來源與狀態。

## 常用命令

從專案資料夾執行：

```powershell
cd "C:\Users\User\Documents\Switch ETF\Market-High-Monitor"
python -B scripts\market_monitor_web_gui.py
```

離線檢查快取與設定：

```powershell
cd "C:\Users\User\Documents\Switch ETF\Market-High-Monitor"
python -B scripts\market_monitor_web_gui.py --check
```

單元測試：

```powershell
cd "C:\Users\User\Documents\Switch ETF\Market-High-Monitor"
python -B -m unittest -v tests.test_market_monitor
```

啟動時不要自動更新：

```powershell
cd "C:\Users\User\Documents\Switch ETF\Market-High-Monitor"
python -B scripts\market_monitor_web_gui.py --no-auto-update
```

## 資料與產物

- 已追蹤的種子/快取 CSV 位於 `data/history/market_indices/*_daily.csv`。
- raw response、`update_manifest_*.json`、server log、verification 截圖與 tmp 產物不應納入 commit。
- 目前 master 工作區仍保留多個未追蹤 raw、manifest、log、verification、tmp 產物；這些是刻意保留，不要清理或提交，除非使用者明確要求。

## 已知資料限制

- 第三方資料來源不是官方交易所資料。
- Yahoo Finance chart API 雖然請求 `range=max&interval=1d`，但在實測中部分市場 raw JSON 可能回傳非每日粒度，例如 `dataGranularity: 3mo`。
- 因此修正資料層前，距高點百分比可作為功能展示，不宜當正式精準數字。
- 後續應在 provider 層檢查實際粒度；若不是 `1d`，應標示 `unconfirmed` 或改用可取得每日歷史資料的分段下載/備援來源。

## 建議下一步

1. 修正資料層，避免把非每日資料當成每日歷史盤中高點。
2. 調整啟動更新策略：保留先顯示快取，但只有在無快取、跨交易日或超過指定時間門檻時自動下載。
3. 保留手動「更新資料」作為強制刷新。
4. 補 `favicon.ico` 或調整前端，降低非功能性 404 log。
5. 修正後重新跑單元測試、`--check`、桌面與手機 viewport GUI 驗證。

## Git 注意

- Windows 版後續工作目錄使用 `C:\Users\User\Documents\Switch ETF`。
- Android APK 後續工作目錄使用 `C:\Users\User\Documents\Switch ETF-Android-APK`。
- 同一個 Git repo 共用 `origin` remote；Windows 版推 `master`，Android 版推 `codex/market-high-monitor-android-apk`。

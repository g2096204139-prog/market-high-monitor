# Market High Monitor

獨立本機 web GUI，用來監控台灣與主要國際市場距離歷史盤中高點的位置。

交接與後續注意事項請見 `HANDOFF.md`。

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

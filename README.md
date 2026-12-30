# MathStatisticalAnalysis-v3

數學統計分析：策略排行、下期組合與逐期紀錄。所有資料與計算都留在本機。

目前有程式骨架、資料庫、排行計算與轉換程式。轉換只用小樣驗證過，還沒有轉入全部資料，畫面也還沒接上。

## 啟動

需要 [uv](https://docs.astral.sh/uv/) 與 Node.js 20.19 以上版本。

```bash
./msa run
```

第一次會安裝套件並編譯畫面，之後只在畫面有修改時才重新編譯。

## 測試

```bash
uv run --frozen pytest
npm --prefix frontend test
```

第一次下載後，測試會提醒設定匿名提交信箱與推送前檢查，照它印出的指令執行即可。之後每次推送前，都會自動檢查有沒有帶出資料檔、本機路徑、信箱或金鑰。

舊系統的正式庫在這台電腦上時，可以多跑一項驗收（約 1 分半），確認比對工具沒有漏抓，並把 13 個策略的小樣轉進暫存檔逐組核對：

```bash
MSA_LEGACY_DB=舊正式庫的路徑 uv run --frozen pytest tests/test_legacy_real.py
```

## 結構

| 位置 | 內容 |
|---|---|
| `src/msa/` | 後端與唯一的指令入口 |
| `src/msa/store.py` | 正式資料庫的格式，以及寫在資料庫裡的擋錯規則 |
| `src/msa/ranking.py` | 唯一的排行函式：名次、基準、結構增益、預測增益 |
| `src/msa/chance.py` | 隨機基準與精確期望值，全部用整數計數 |
| `src/msa/legacy/` | 讀取舊系統、固定轉檔基準、轉換、新舊結果比對；轉換完成後整個刪除 |
| `frontend/` | 畫面（Vue 3、TypeScript） |
| `tests/` | 後端測試、用語檢查、公開庫檢查；`reference.py` 是獨立的核對程式 |
| `AGENTS.md` | 開發規則 |

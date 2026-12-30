# MathStatisticalAnalysis-v3

數學統計分析：策略排行、下期組合與逐期紀錄。所有資料與計算都留在本機。

目前是第 3 階段（程式骨架），還沒有資料。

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

## 結構

| 位置 | 內容 |
|---|---|
| `src/msa/` | 後端與唯一的指令入口 |
| `frontend/` | 畫面（Vue 3、TypeScript） |
| `tests/` | 後端測試、用語檢查、公開庫檢查 |
| `AGENTS.md` | 開發規則 |

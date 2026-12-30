# MathStatisticalAnalysis-v3

數學統計分析：策略排行、下期組合與逐期紀錄。所有資料與計算都留在本機。

目前有程式骨架、資料庫、排行計算與轉換程式。畫面還沒接上資料。

## 啟動

需要 [uv](https://docs.astral.sh/uv/) 與 Node.js 20.19 以上版本。

```bash
./msa run
```

第一次會安裝套件並編譯畫面，之後只在畫面有修改時才重新編譯。

## 轉入舊系統的結果

只需要做一次。舊正式庫只讀不寫，也只讀到挑選期終點：

```bash
./msa run --convert 舊正式庫的路徑
```

依序核對舊正式庫的雜湊、轉換、逐組比對，最後再核對一次雜湊。全部通過，才會出現 `data/msa.db`；任何一項不符都不會啟用。可以隨時按 Ctrl+C 停止，重新執行會接續。已經有正式資料庫時會拒絕，不會覆蓋。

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

## 目錄

檔案只能放在下表的位置。清單寫在 `src/msa/places.py`，測試與推送前檢查會擋下放錯的檔案；要新增位置，先由 Owner 同意。`data/` 與 `work/` 只留在這台電腦，不會提交。

| 位置 | 可以放的檔案 | 用途 |
|---|---|---|
| `最上層` | `AGENTS.md`、`CLAUDE.md`、`LICENSE`、`README.md`、`msa`、`pyproject.toml`、`uv.lock`、`.gitignore`、`.python-version` | 說明、規則、設定，以及唯一的指令 |
| `.githooks/` | `pre-push` | 推送前檢查 |
| `.github/workflows/` | `*.yml` | GitHub 自動測試 |
| `src/msa/` | `*.py` | 後端。一個檔案只負責一件事 |
| `src/msa/legacy/` | `*.py`、`baseline.json` | 讀取舊系統、轉換與比對。切換後整個刪除 |
| `src/msa/strategies/` | `*.py` | 策略的登記與共同介面（階段 7） |
| `src/msa/strategies/b649/` | `*.py` | 只給 B649 用的策略（階段 7） |
| `src/msa/strategies/p638/` | `*.py` | 只給 P638 用的策略（階段 7） |
| `src/msa/strategies/t539/` | `*.py` | 只給 T539 用的策略（階段 7） |
| `src/msa/strategies/shared/` | `*.py` | 兩個以上類別共用的策略程式（階段 7） |
| `src/msa/strategies/tables/` | `*.json` | 策略的固定參數表。逐期組合與成績不能放（階段 7） |
| `frontend/` | `index.html`、`package.json`、`package-lock.json`、`tsconfig.json`、`tsconfig.*.json`、`vite.config.ts` | 畫面的設定 |
| `frontend/public/` | `*.svg` | 圖示 |
| `frontend/src/` | `*.vue`、`*.ts`、`*.css` | 畫面共用的程式與樣式 |
| `frontend/src/views/` | `*View.vue` | 一個畫面一個檔案 |
| `frontend/src/components/` | `*.vue` | 畫面共用的元件與策略詳情抽屜（階段 8） |
| `frontend/tests/` | `*.test.ts` | 畫面測試 |
| `tests/` | `test_*.py`、`legacy_sample.py`、`public_safety.py`、`reference.py` | 後端測試、推送前檢查，以及獨立的核對程式 |
| `data/` | `msa.db`、`msa.db-wal`、`msa.db-shm`、`msa.db-journal` | 唯一的正式資料庫。核對過才會放進來 |
| `data/backup/` | `msa-*.db.gz` | 正式資料庫的備份，只留最新一份（階段 10） |
| `data/warm/ranking/` | `*.warm` | 排行用的暖機狀態，只算到挑選期終點（階段 10） |
| `data/warm/next/` | `*.warm` | 預測下一期用的暖機狀態，排行不能讀（階段 10） |
| `data/upload/` | 不限 | 你放進來的期次檔案。程式只讀，不改也不刪（階段 11） |
| `work/convert/` | 程式自己的暫存 | 把舊正式庫轉進新資料庫 |
| `work/backfill/` | 程式自己的暫存 | 補算缺少的期數（階段 10） |
| `work/import/` | 程式自己的暫存 | 轉入等待匯入的結果（階段 12） |

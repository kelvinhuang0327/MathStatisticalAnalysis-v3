# MathStatisticalAnalysis-v3

數學統計分析：策略排行、下期組合與逐期紀錄。所有資料與計算都留在本機。

目前有資料庫、排行計算、轉換程式、排行與策略詳情、預測下一期與系統狀態，全部啟用中的策略程式、補算，以及期次更新。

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

## 補算

啟用中的策略缺哪些期數，就只算那些。策略登記表（`src/msa/strategies/catalog.py`）新增、資料庫還沒有的策略，會先登記並啟用。在「系統狀態」頁按「補算」，或不開畫面直接執行：

```bash
./msa run --backfill
```

最多 4 個程序計算，只由一個程序寫入。可以隨時停止或中斷，已寫入的都保留，再執行一次會接續。每個策略補算前，會先重算一筆存好的結果；算出來不同就不補，並列出名稱。保留期與空窗期不算。

### 事前固定

補算時，也會用目前為止的全部期次算出下一期的組合，存進 `ahead` 表。這樣日後能證明成績不是事後才算的：

- 每期晚上 8 點截止，過了就不存。時間由資料庫填入，存好後不能修改或刪除。
- 每一筆都記著當時最後一期的指紋，所以看得出用了哪些期次。更正期次之後會另外存一筆，原本的保留。
- 那一期有結果之後，用同樣的資料重算。組合完全相同，而且固定的時間早於實際日期，才標成「事前固定」；其他都是「事後重算」，兩種分開計數。用同樣的資料算出來卻不同時，會列出策略名稱。
- 舊的資料庫會在下一次執行時自動補上這張表，原有內容不動。

「下期組合」頁直接讀這張表，三個類別都看得到，並只計算選到的那個組數；號碼完全相同的策略合併成一列，沒有名次的策略也會顯示原因。B649 若舊系統的預測檔期號相同，會另外保留舊系統獨有的「N 個策略的共識」與「固定的分散排法」。

要趕在每次截止前執行一次 `./msa run --update`，那一期才會有事前固定的組合。

## 沒有名次的策略

參數如果是看過挑選期終點之後的資料才挑出來的，挑選期的成績就不能代表它真的會選。這類策略保留結果與成績，但不給名次，畫面上會說明原因；使用它們結果的策略也一樣。

名單在 `src/msa/strategies/lookahead.py`，來自舊系統的參數來源清單，加上寫死同一組設定的策略。新策略執行到名單裡的程式卻沒有登記時，測試會失敗；新策略自己的參數用到未來資料時，要由人登記。

## 期次更新

在「系統狀態」頁按「更新到最新」，或不開畫面直接執行：

```bash
./msa run --update
```

從官方網站取得，也會讀 `data/upload/` 裡的檔案（官方下載的 CSV，或裝著 CSV 的 ZIP），也可以在畫面上手動輸入一期。完成後自動補算，最新的期次先算。

- 只從最後一期往後接。中間缺一期就停在那裡，並列出缺哪一期。
- 內容相同的略過，重複上傳不會重複加入。
- 同一期有不同的內容時不寫入，由你選。更正已經存在的期次，會刪除那一期起的成績再重算；挑選期的資料不能改。
- 新期次的成績標明「事前固定」或「事後重算」，都不列入排行。
- 不開畫面執行時，有缺期、不同的內容或讀不到來源，結束代碼就不是 0。
- 補算完成後會自動備份正式資料庫；備份失敗時會印出原因且結束代碼不是 0，但已經更新的期次與成績不受影響。

## 備份與還原

`./msa run --update` 更新並補算完成後，會自動備份 `data/msa.db`。內容和最近一次備份相同時會略過，不重做。

備份依序執行以下步驟，任何一步失敗都不會影響前一份備份：

1. 用 SQLite 的線上備份取得一致的複本（正式資料庫以唯讀方式開啟）。
2. 壓縮到 `work/backup/`。
3. 解壓縮到 `work/backup/`。
4. 執行 `quick_check`。
5. 核對結構、觸發條件、每張表的筆數與內容都和複本相同。
6. 放進 `data/backup/`，最後才刪掉前一份。

只保留最新一份，檔名為 `msa-` 加上台灣時間（例如 `msa-20261231-220512.db.gz`）。空間不足時不會開始，並說明還需要多少空間。

需要從最新備份還原時：

```bash
./msa run --restore
```

還原前同樣會先解壓縮到 `work/backup/` 並完成核對，通過後才放到 `data/msa.db`。如果已經有 `data/msa.db`，一律拒絕且不提供強制覆蓋的選項。

資料庫壞掉要還原時，把 `data/msa.db` 和它旁邊的 `msa.db-journal`、`msa.db-wal`、`msa.db-shm` 一起移到別的地方。只移走 `msa.db` 的話，SQLite 會把舊的日誌檔寫進還原好的資料庫，所以程式也會拒絕。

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

策略程式的核對分兩種。自動測試用造出來的期次，和舊系統的結果比對；這台電腦有正式資料庫時，可以再重算真正的期數，每個策略抽 2 期約 40 秒：

```bash
MSA_VERIFY=2 uv run --frozen pytest tests/test_strategies_real.py
```

階段 13 的新舊系統完整比對只在指定舊程式庫時執行，會核對切換後期次與已固定的下一期，並檢查舊系統排程當時存下的 B649 組合（約 4 分鐘）：

```bash
MSA_PARALLEL_OLD='舊程式庫的路徑' uv run --frozen pytest -s tests/test_parallel_real.py
```

## 策略

策略只做一件事：輸入目標期以前的期次，輸出目標期的組合。

- 用法是 `find(類別, 名稱).pick(更早的期次, 目標期)`，寫在 `src/msa/strategies/__init__.py`。
- 名稱與執行方式登記在 `catalog.py`。結構版（`_layout`）與期序修正版（`__source_order_v1`）由名稱結尾決定，不用另外登記。例外：只重排母策略原有號碼、不改用 `tables/layouts.json` 的結構版（P638 的第二區不變），另外列在 `catalog.py` 的 `PRESERVE_NUMBERS`。
- 已知最好的排法在 `tables/layouts.json`，三個類別都在同一個檔案。換了排法，結構版的結果就會改變。
- 新找到的排法加進 `tables/fixed.json`，登記成新的策略，不改 `layouts.json`。
- 演算法是從舊系統原樣搬來的，奇怪的地方也照留。要改就登記成新的策略，不改原來的，否則存好的結果會對不上。
- 程式註解裡的來源檔案（`LotteryNewMeraged/…`，或 donor commit `49a25eff…`）都在 GitHub 的 [number-pattern-research](https://github.com/kelvinhuang0327/number-pattern-research)，用註解寫的 commit 查。這裡只留出處，執行時不讀那個程式庫，也不需要在電腦上保留舊的 `LotteryNew` 資料夾。

## 目錄

檔案只能放在下表的位置。清單寫在 `src/msa/places.py`，測試與推送前檢查會擋下放錯的檔案；要新增位置，先由 Owner 同意。`data/` 與 `work/` 只留在這台電腦，不會提交。

| 位置 | 可以放的檔案 | 用途 |
|---|---|---|
| `最上層` | `AGENTS.md`、`CLAUDE.md`、`LICENSE`、`README.md`、`msa`、`pyproject.toml`、`uv.lock`、`.gitignore`、`.python-version` | 說明、規則、設定，以及唯一的指令 |
| `.githooks/` | `pre-push` | 推送前檢查 |
| `.github/workflows/` | `*.yml` | GitHub 自動測試 |
| `src/msa/` | `*.py` | 後端。一個檔案只負責一件事 |
| `src/msa/legacy/` | `*.py`、`baseline.json` | 讀取舊系統、轉換與比對。切換後整個刪除 |
| `src/msa/strategies/` | `*.py` | 策略的登記與共同介面 |
| `src/msa/strategies/b649/` | `*.py` | 只給 B649 用的策略 |
| `src/msa/strategies/p638/` | `*.py` | 只給 P638 用的策略 |
| `src/msa/strategies/t539/` | `*.py` | 只給 T539 用的策略 |
| `src/msa/strategies/shared/` | `*.py` | 兩個以上類別共用的策略程式 |
| `src/msa/strategies/tables/` | `*.json` | 策略的固定參數表。逐期組合與成績不能放 |
| `frontend/` | `index.html`、`package.json`、`package-lock.json`、`tsconfig.json`、`tsconfig.*.json`、`vite.config.ts` | 畫面的設定 |
| `frontend/public/` | `*.svg` | 圖示 |
| `frontend/src/` | `*.vue`、`*.ts`、`*.css` | 畫面共用的程式與樣式 |
| `frontend/src/views/` | `*View.vue` | 一個畫面一個檔案 |
| `frontend/src/components/` | `*.vue` | 畫面共用的元件與策略詳情抽屜 |
| `frontend/tests/` | `*.test.ts` | 畫面測試 |
| `tests/` | `test_*.py`、`legacy_sample.py`、`public_safety.py`、`reference.py` | 後端測試、推送前檢查，以及獨立的核對程式 |
| `data/` | `msa.db`、`msa.db-wal`、`msa.db-shm`、`msa.db-journal` | 唯一的正式資料庫。核對過才會放進來 |
| `data/backup/` | `msa-*.db.gz` | 正式資料庫的備份，只留最新一份 |
| `data/warm/ranking/` | `*.warm` | 排行用的暖機狀態，只算到挑選期終點（階段 10） |
| `data/warm/next/` | `*.warm` | 預測下一期用的暖機狀態，排行不能讀（階段 10） |
| `data/upload/` | 不限 | 你放進來的期次檔案。程式只讀，不改也不刪 |
| `work/convert/` | 程式自己的暫存 | 把舊正式庫轉進新資料庫 |
| `work/backfill/` | 程式自己的暫存 | 補算缺少的期數 |
| `work/backup/` | 程式自己的暫存 | 備份與還原正式資料庫 |
| `work/import/` | 程式自己的暫存 | 轉入等待匯入的結果（階段 12） |

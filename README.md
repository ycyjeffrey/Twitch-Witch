# Twitch Witch — Twitch 聊天室典藏與頻道互動分析系統

> **國立臺灣大學 資料庫管理（DB115-1）期末專案**  
> 結合 **PostgreSQL 16（15 張正規化關聯表 + MVCC 交易併行控制 + `pg_trgm` 全文索引）** 與 **MongoDB 7（觀眾搜尋與對話樹點閱行為紀錄）** 之 Client-Server 分離全端分析平台。

---

## 1. 系統特色與架構亮點

1. **嚴格 Client-Server 分離與雙開併行控制**：
   - 前端（Vue 3 + Vite + Tailwind CSS + Chart.js）獨立運行於 `http://localhost:5173`。
   - 後端（FastAPI + `psycopg3` Connection Pool + `pymongo`）運行於 `http://localhost:8000`（內建 `/docs` 互動式 Swagger API 文件）。
   - 支援開啟 **2 個以上瀏覽器視窗** 同時操作，透過 PostgreSQL `SELECT ... FOR UPDATE` 列級鎖、樂觀鎖（`expected_updated_at`）與 `ON CONFLICT` 原子交易防止 Lost Update 與 Race Condition。
2. **雙資料庫混合架構（RDBMS + NoSQL）**：
   - **PostgreSQL 16**：儲存使用者、直播場次、自訂標籤（`tag` + `stream_tag` 複合外鍵確保同頻道一致性）、事件超類別與 7 大子類別表、`WITH RECURSIVE` 多層對話樹、收藏與追蹤關鍵字。
   - **MongoDB 7**：即時記錄使用者搜尋關鍵字（`search_logs`）與展開對話樹行為（`thread_view_logs`），並以 Aggregation Pipeline 驅動「熱門回顧話題與對話串」分析。
3. **深度頻道互動分析（回應助教建議延伸）**：
   - **自訂 Tag 與遊戲分類互動流速矩陣**（每小時訊息熱度、回覆率、場均 Bits 與新訂閱比較）。
   - **單場直播時間軸高光偵測**（自動標註聊天室與小奇點爆發峰值區間）。
   - **核心互動觀眾綜合排行榜** 與 **NoSQL 觀眾回顧行為洞察**。
4. **大規模壓測與索引實測加速**：
   - 內建 `db/seed.py` 支援一鍵生成最高 **120,000+ 筆** 擬真事件與對話串；建立 `pg_trgm` GIN 與複合索引後，模糊關鍵字查詢實測加速最高達 **287 倍**（詳見 `docs/performance-concurrency.md`）。

---

## 2. 三分鐘快速啟動指南（支援 Windows / macOS / Linux）

### 前置需求 (Prerequisites)
- **Docker Desktop**：Windows 需啟用 WSL 2 後端並確認 Docker Desktop 已啟動；macOS / Linux 啟動 Docker Desktop（或 Docker Engine + Compose）
- **Python 3.11+**：Windows 安裝時建議勾選 `Add python.exe to PATH`
- **Node.js 20+ & npm**
- **Git**

### Step 1：啟動雙資料庫（PostgreSQL 16 + MongoDB 7）、安裝 Python 套件並匯入資料

先於專案根目錄啟動雙資料庫容器（**Windows / macOS / Linux 指令相同**；首次啟動會自動掛載 `db/schema.sql`、`db/indexes.sql` 與 `db/mongo_init.js`）：

```bash
docker compose up -d
docker compose ps
```

確認 `twitch_witch_pg`（`localhost:5433`，避開本機預設 `5432` 衝突）與 `twitch_witch_mongo`（`localhost:27017`）皆顯示為 `healthy` 後，依作業系統執行下列指令建立虛擬環境、安裝套件並匯入種子資料：

- **🍎 macOS / 🐧 Linux（`zsh` / `bash`）**：
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r backend/requirements.txt
  .venv/bin/python db/seed.py --scale medium
  ```

- **🪟 Windows（`PowerShell` 或 `CMD` — 免執行 `Activate.ps1`，完全避開 PowerShell `ExecutionPolicy` 權限阻擋）**：
  ```powershell
  python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r backend/requirements.txt
  .venv\Scripts\python db/seed.py --scale medium
  ```
  > 💡 若 Windows 使用 Python Launcher 亦可將第一行改為 `py -3 -m venv .venv`；`--scale` 可選 `small` [1.5k] / `medium` [25k，符合課程萬筆要求] / `large` [120k]。

### Step 2：啟動 FastAPI 後端伺服器（Port 8000，免設 `PYTHONPATH`）

透過 Uvicorn 原生跨平台參數 `--app-dir backend` 啟動後端，無須在任何作業系統手動設定 `PYTHONPATH`：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

- **🪟 Windows（`PowerShell` / `CMD`）**：
  ```powershell
  .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

> 💡 若目前已手動啟用虛擬環境，三個作業系統皆可直接執行相同指令：`uvicorn app.main:app --app-dir backend --reload --port 8000`。

- 健康檢查：`http://localhost:8000/api/health`（確認 `postgres: true, mongodb: true`）
- 互動式 API 文件：`http://localhost:8000/docs`

### Step 3：啟動 Vue 3 前端介面（Port 5173 — Windows / macOS / Linux 指令相同）

於專案根目錄另開第二個終端機視窗：

```bash
cd frontend
npm install
npm run dev
```

打開瀏覽器前往 **`http://localhost:5173`** 即可體驗完整 7 大功能頁面！

---

## 3. 如何展示「雙前端視窗同步與併行控制」

1. 開啟兩個瀏覽器視窗 **Tab A** 與 **Tab B**，皆連向 `http://localhost:5173`。
2. **即時事件同步展示**：在 Tab A 左下角 **EventSub Simulator** 點擊 `+ Chat Msg` 或 `+ 300 Bits`，切至 Tab B 點擊 `Sync`，即可看到最新聊天訊息、儀表板統計與事件列表同步更新。
3. **併行交易保護展示**：在 `Stream Management` 頁面同時對場次標記自訂 Tag，或執行 `.venv/bin/python -m pytest tests/concurrency -v`（Windows：`.venv\Scripts\python -m pytest tests/concurrency -v`）直接驗證多執行緒併發修改同一 Tag 時由樂觀鎖與 `SELECT ... FOR UPDATE` 攔截衝突（回傳 `409 Conflict`，絕不發生覆寫遺失）。

---

## 4. 一鍵執行全套自動化測試（179 項測試）

專案根目錄 `pytest.ini` 已預先設定 `pythonpath = . backend` 與 `testpaths = tests`，**任何作業系統皆無須設定 `PYTHONPATH`**。在 `docker compose up -d` 並執行過 `db/seed.py` 後，於專案根目錄執行：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  .venv/bin/python -m pytest -v
  ```

- **🪟 Windows（`PowerShell` / `CMD`）**：
  ```powershell
  .venv\Scripts\python -m pytest -v
  ```

- **無 Docker 離線 Mock 模式快速測試**：
  - **macOS / Linux**：`DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -v`
  - **Windows PowerShell**：`$env:DATA_BACKEND="mock"; .venv\Scripts\python -m pytest tests/functional tests/e2e -v; Remove-Item Env:DATA_BACKEND`
  - **Windows CMD**：`set "DATA_BACKEND=mock" && .venv\Scripts\python -m pytest tests/functional tests/e2e -v & set "DATA_BACKEND="`

全套共 **179 項測試**，包含：
- `tests/functional/`：75 項 REST API 業務邏輯測試
- `tests/db/`：88 項資料表約束、Trigger 與 Q1–Q10 核心查詢測試
- `tests/concurrency/`：8 項多客戶端併發交易隔離與鎖定測試
- `tests/e2e/`：8 項前後端連通、角色導覽邊界、全頁面工作流與跨平台 Windows / Unix 支援測試

---

## 5. 資料庫備份匯出與還原（跨平台工具）

專案提供跨平台 Python 腳本 `scripts/backup_db.py`（支援 Windows PowerShell / CMD、macOS 與 Linux，直接以二進位串流匯出與還原 PostgreSQL SQL Dump 及 MongoDB Archive 至 `backups/`，完全避免 Windows Shell 編碼損毀；`backups/` 已由 `.gitignore` 排除），同時保留 `scripts/backup_db.sh` 供 Unix 環境選用：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  .venv/bin/python scripts/backup_db.py export
  .venv/bin/python scripts/backup_db.py restore
  # （macOS / Linux 亦可繼續使用：bash scripts/backup_db.sh export | restore）
  ```

- **🪟 Windows（`PowerShell` / `CMD`）**：
  ```powershell
  .venv\Scripts\python scripts/backup_db.py export
  .venv\Scripts\python scripts/backup_db.py restore
  ```

---

## 6. 跨平台常見問題排解（Windows / macOS / Linux Troubleshooting）

1. **Windows PowerShell 出現 `Activate.ps1 cannot be loaded because running scripts is disabled`**：直接使用本文件提供的 `.venv\Scripts\python -m ...` 指令即可完全繞過，無須修改系統 `ExecutionPolicy`。
2. **Windows 出現 `PYTHONPATH=backend is not recognized`**：本專案已改用 `--app-dir backend` 與 `pytest.ini`，請勿在 PowerShell / CMD 前綴 Bash 環境變數語法。
3. **Windows 換行符號（CRLF vs. LF）**：專案根目錄 `.gitattributes` 已鎖定 `* text=auto eol=lf`，確保 Docker 掛載 `db/*.sql` 與 `db/mongo_init.js` 不受 `\r\n` 影響；若為舊有 clone，可執行 `git add --renormalize .` 或重新 `git clone`。
4. **連接埠衝突或 Docker 未啟動**：確認 Docker Desktop 顯示 Running；預設 PostgreSQL 使用本機 `5433` 避開系統內建 `5432`。

---

## 7. 專案目錄與技術文件索引（期末報告直接取用）

- [`docs/api-contract.md`](docs/api-contract.md)：前後端與資料庫共用 REST API 與 JSON 契約規格
- [`docs/frontend.md`](docs/frontend.md)：Vue 3 元件架構與 Figma 7 大畫面對應說明
- [`docs/backend.md`](docs/backend.md)：FastAPI 路由模組、Webhook 冪等去重與 Simulator 設計
- [`docs/database-sql.md`](docs/database-sql.md)：PostgreSQL 15 張表 Schema、助教回饋修正對照與 **10 組核心 SQL／MongoDB 查詢詳解**
- [`docs/performance-concurrency.md`](docs/performance-concurrency.md)：MVCC／Row Lock 併行控制設計與 **12 萬筆資料 `EXPLAIN ANALYZE` 建索引前後實測比較**
- [`docs/testing.md`](docs/testing.md)：四層自動化測試說明與壓測指令

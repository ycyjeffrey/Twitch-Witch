# Twitch Witch — Twitch 聊天室典藏與頻道互動分析系統

> **國立臺灣大學 資料庫管理（DB115-1）期末專案**  
> **Vue 3 + FastAPI + PostgreSQL 16（17 張正規化關聯表）+ MongoDB 7（4 個 collections）** Client-Server 分離全端分析平台。  
> 📖 完整 ER／Schema 設計、10 組核心 SQL／NoSQL 查詢、12 萬筆 `EXPLAIN ANALYZE` 索引加速實測與 Railway／OAuth 部署細節皆收錄於書面報告與 [`docs/`](#-技術文件索引) 目錄；本頁專注說明**如何快速運行與驗證系統**。

---

## 🚀 助教快速測試指南（三選一）

| 測試方式 | 適用情境 | 需要 Docker / DB | 需要 Twitch 登入 | 可測功能範圍 |
| :--- | :--- | :---: | :---: | :--- |
| **[方式 A：線上正式網站](#方式-a線上正式網站免安裝有-twitch-帳號)** | 有 Twitch 帳號，想直接免安裝試用 | ❌ 不需要 | ✅ 需要 | Guest / User / Broadcaster 完整功能（**除 Admin 外**） |
| **[方式 B：本機 Full DB 模式](#方式-b本機-full-db-模式真實-pg--mongodb免-twitch-登入)** | 驗證真實 PG + MongoDB、Admin、雙分頁併行控制與 234 項測試 | ✅ Docker Desktop | ❌ 不需要（`ENABLE_DEV_LOGIN=true`） | **全部功能（含 Admin）** + 真實雙資料庫 + 自動化測試 |
| **[方式 C：離線 Mock 模式](#方式-c免-docker-離線-mock-模式1-分鐘快速試用)** | 不開 Docker、不登入 Twitch，1 分鐘快速體驗介面與事件推播 | ❌ 不需要 | ❌ 不需要 | **全部頁面（含 Admin）** + 側邊欄 **Event Simulator 抽屜** |

---

### 方式 A：線上正式網站（免安裝、有 Twitch 帳號）

直接開啟已部署的線上服務：
👉 **https://twitch-witch-production.up.railway.app/**

1. **未登入（Guest）**：可唯讀瀏覽 **Message Search**（支援 `pg_trgm` 模糊搜尋與 `WITH RECURSIVE` 多層對話串展開）。
2. **點擊側邊欄 `Login with Twitch`（User）**：基本登入（不請求 EventSub 權限），解鎖 **Event Search**、**Collections**、**Keyword Tracking** 與書籤收藏（嚴格限定本人資料）。
3. **點擊側邊欄 `Authorize Broadcaster`（Broadcaster）**：授權實況主權限，解鎖 **Dashboard**、**Analytics**（含時間軸高光與 MongoDB 行為洞察）與 **Stream Management / Custom Tags**；隨時可於側邊欄執行 **Revoke Broadcaster** 或 **Revoke All & Disconnect** 撤銷 Twitch Token。

> ℹ️ 線上正式站點依安全規範停用開發者後門登入（`ENABLE_DEV_LOGIN=false`），若需測試 **Admin 跨頻道檢視**、**無 Twitch 帳號試用**或**234 項自動化測試**，請使用下方方式 B 或方式 C。

---

### 方式 B：本機 Full DB 模式（真實 PG + MongoDB，免 Twitch 登入）

#### 前置需求
- **Docker Desktop**（Windows 需啟用 WSL 2）、**Python 3.11+**、**Node.js 20+ & npm**

#### Step 1：啟動雙資料庫、安裝 Python 套件並還原隨附備份資料

專案根目錄已隨附完整雙資料庫備份檔（`backups/postgres_backup.sql` 與 `backups/mongo_backup.archive.gz`，含 25,000 筆事件，日期已對齊近期展示區間）：

```bash
docker compose up -d
docker compose ps   # 確認 twitch_witch_pg (localhost:5433) 與 twitch_witch_mongo (27017) 為 healthy
```

建立 `.venv`、安裝套件並一鍵還原備份（**Windows 免執行 `Activate.ps1`，避開 PowerShell 權限限制**）：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r backend/requirements.txt
  .venv/bin/python scripts/backup_db.py restore
  ```
- **🪟 Windows（`PowerShell` / `CMD`）**：
  ```powershell
  python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r backend/requirements.txt
  .venv\Scripts\python scripts/backup_db.py restore
  ```

> 💡 如需自行重新生成資料（而非還原備份），可執行 `db/seed.py --scale medium --base-now`（`--scale` 可選 `small` [1.5k] / `medium` [25k] / `large` [120k]；不加 `--base-now` 時預設錨定 `2026-11-05` 供 `tests/db/` 固定重現）。

#### Step 2：以 `ENABLE_DEV_LOGIN=true` 啟動 FastAPI 後端（Port 8000）

加上 `ENABLE_DEV_LOGIN=true` 即可在真實雙資料庫模式下免 Twitch OAuth 一鍵登入示範管理員（`u_shroud`）：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  ENABLE_DEV_LOGIN=true .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows PowerShell**：
  ```powershell
  $env:ENABLE_DEV_LOGIN="true"; .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows CMD**：
  ```cmd
  set ENABLE_DEV_LOGIN=true && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

> 健康檢查：`http://localhost:8000/api/health`（確認 `postgres: true, mongodb: true`）｜Swagger API 文件：`http://localhost:8000/docs`

#### Step 3：啟動 Vue 3 前端（Port 5173）並一鍵登入

另開第二個終端機視窗（Windows / macOS / Linux 指令相同）：

```bash
cd frontend
npm install
npm run dev
```

開啟 **`http://localhost:5173`**，點擊側邊欄 **Demo Admin Login（示範管理員登入）**，即可同時解鎖 **Admin**、**Broadcaster** 與 **Viewer** 所有分頁。

---

### 方式 C：免 Docker 離線 Mock 模式（1 分鐘快速試用）

不需 Docker 或 Twitch 帳號（仍需先完成 `.venv` 安裝 `backend/requirements.txt` 與 `frontend/` 的 `npm install`）：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  DATA_BACKEND=mock .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows PowerShell**：
  ```powershell
  $env:DATA_BACKEND="mock"; .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows CMD**：
  ```cmd
  set DATA_BACKEND=mock && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

再於 `frontend/` 執行 `npm run dev` 開啟 `http://localhost:5173`：
- 點擊側邊欄 **Demo Admin Login（示範管理員登入）** 一鍵登入（`u_shroud`，具 Admin + Broadcaster 權限）。
- 點擊側邊欄 **Event Simulator** 抽屜（嚴格限定 Mock 模式，Full DB 模式回傳 `404`），可即時發送 8 類 EventSub 事件並觀察各頁面同步更新。

---

## 🔄 雙分頁併行控制展示（樂觀鎖 `409 Conflict`）

驗證多視窗同時寫入保護（方式 B 或方式 C 皆可操作）：

1. 開啟兩個瀏覽器分頁 **Tab A** 與 **Tab B** 前往 `http://localhost:5173`，登入後皆進入 **Stream Management** 頁面。
2. 在 Tab A 與 Tab B 對**同一個自訂 Tag** 點擊 **Edit（編輯）** 展開編輯表單。
3. 先於 **Tab A** 修改名稱或說明並儲存（成功 `200`，後端更新 `updated_at`）。
4. 切回尚未重新整理的 **Tab B** 送出儲存（帶舊版 `expected_updated_at`），前端即會觸發 **`409 Conflict` 樂觀鎖衝突警示**並提示重新載入最新版本後重試，防止 Lost Update。

---

## ✅ 自動化測試與備份工具

專案根目錄 `pytest.ini` 已設定 `pythonpath = . backend`，全平台皆免設 `PYTHONPATH`：

- **全套 234 項測試（需啟動 Docker 雙資料庫並先還原或執行 `db/seed.py`）**：
  - macOS / Linux：`.venv/bin/python -m pytest -v`
  - Windows：`.venv\Scripts\python -m pytest -v`
  - 涵蓋 `tests/functional/`（131）、`tests/db/`（87）、`tests/concurrency/`（8）、`tests/e2e/`（8）
- **單獨驗證多執行緒併行測試（8 項）**：
  - macOS / Linux：`.venv/bin/python -m pytest tests/concurrency/test_multi_client_concurrency.py -v`
  - Windows：`.venv\Scripts\python -m pytest tests/concurrency/test_multi_client_concurrency.py -v`
- **免 Docker 離線 Mock 測試（139 項）**：
  - macOS / Linux：`DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -v`
  - Windows PowerShell：`$env:DATA_BACKEND="mock"; .venv\Scripts\python -m pytest tests/functional tests/e2e -v; Remove-Item Env:DATA_BACKEND`
- **雙資料庫備份匯出／還原**（`backups/postgres_backup.sql`、`backups/mongo_backup.archive.gz`）：
  - macOS / Linux：`.venv/bin/python scripts/backup_db.py export | restore`
  - Windows：`.venv\Scripts\python scripts/backup_db.py export | restore`

---

## 🛠️ 跨平台常見排解

- **Windows PowerShell 拒絕執行 `Activate.ps1`**：直接使用 `.venv\Scripts\python -m ...`（如上方指令）即可完全繞過。
- **PostgreSQL 埠號**：Docker Compose 預設對應本機 `5433` 以避開系統既有 `5432`。
- **Windows 換行符號（CRLF）**：根目錄 `.gitattributes` 已鎖定 `* text=auto eol=lf` 保護 `db/*.sql` 與 `db/mongo_init.js`。

---

## 📚 技術文件索引

- [`docs/database-sql.md`](docs/database-sql.md)：PostgreSQL 17 表 Schema、MongoDB 4 collections、ER 圖與 **Q1–Q10 核心查詢詳解**
- [`docs/performance-concurrency.md`](docs/performance-concurrency.md)：MVCC／Row Lock／樂觀鎖併行設計與 **12 萬筆資料 `EXPLAIN ANALYZE` 建索引前後實測**
- [`docs/backend.md`](docs/backend.md)：FastAPI 路由、Twitch OAuth 2.0 三層權限隔離、EventSub HMAC 驗證與 **Railway 公開 HTTPS 部署指南**
- [`docs/frontend.md`](docs/frontend.md)：Vue 3 元件架構與 7 大頁面說明
- [`docs/api-contract.md`](docs/api-contract.md)：前後端共用 REST API 與 JSON 契約規格
- [`docs/testing.md`](docs/testing.md)：四層自動化測試與壓測說明


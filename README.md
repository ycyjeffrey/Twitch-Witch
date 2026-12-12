# Twitch Witch — Twitch 聊天室典藏與頻道互動分析系統

國立臺灣大學資料庫管理（DB115-1）期末專案。使用 Vue 3、FastAPI、PostgreSQL 16（17 張表）與 MongoDB 7（4 個 collections），提供訊息／事件搜尋、收藏、關鍵字追蹤與頻道分析。

## 助教測試指南

| 方式 | Docker／資料庫 | Twitch 登入 | 範圍 |
|---|---|---|---|
| A：線上網站 | 不需要本機安裝 | 登入後解鎖個人與主播功能 | Guest／User／Broadcaster |
| B：本機 Full DB | 需要 | 可用示範登入取代 | 含 Admin、真實雙資料庫與測試 |
| C：本機 Mock | 不需要 | 不需要 | 示範資料、Admin 與事件模擬器 |

### 方式 A：線上正式網站（免安裝、有 Twitch 帳號）

https://twitch-witch-production.up.railway.app/

1. Guest：可搜尋訊息與展開對話。
2. 點 **Login with Twitch**：使用個人事件搜尋、收藏與關鍵字追蹤。
3. 點 **Authorize Broadcaster**：使用 Dashboard、Analytics 與 Stream Management。可用 **Revoke Broadcaster** 或 **Revoke All & Disconnect** 撤銷授權。

線上停用示範登入（`ENABLE_DEV_LOGIN=false`）；Admin 與自動化測試請用方式 B 或 C。

### 方式 B：本機 Full DB 模式（真實 PG + MongoDB，免 Twitch 登入）

#### 前置需求

- Docker Desktop（Windows 使用 WSL 2）
- Python 3.11+
- Node.js 20+ 與 npm

以下指令從專案根目錄執行。Docker Desktop 須先啟動。

#### Step 1：啟動雙資料庫、安裝 Python 套件並還原隨附備份資料

```bash
docker compose up -d
docker compose ps
```

確認 `twitch_witch_pg`、`twitch_witch_mongo` 為 healthy；本機連接埠分別為 `5433`、`27017`。

**還原會清理／覆寫目標資料庫內容。** 隨附備份位於 `backups/postgres_backup.sql` 與 `backups/mongo_backup.archive.gz`，含 25,000 筆事件。已有需保留的資料時，先備份，不要直接還原。

macOS／Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python scripts/backup_db.py restore
```

Windows PowerShell／CMD：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements.txt
.\.venv\Scripts\python scripts/backup_db.py restore
```

若改用產生器，安裝依賴後以虛擬環境 Python 執行 `db/seed.py --scale medium --base-now`，取代還原步驟。規模為 `small`（1,500）、`medium`（25,000）、`large`（120,000）；不加 `--base-now` 則使用固定日期 `2026-11-05`，供資料庫測試重現。既有資料庫不會因更新程式碼自動套用新版 schema。

#### Step 2：以 `ENABLE_DEV_LOGIN=true` 啟動 FastAPI 後端（Port 8000）

預設連接真實資料庫；若此終端機先前設定過 `DATA_BACKEND=mock`，請先改回 `database`。

macOS／Linux：

```bash
ENABLE_DEV_LOGIN=true .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Windows PowerShell：

```powershell
$env:ENABLE_DEV_LOGIN="true"
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Windows CMD：

```cmd
set ENABLE_DEV_LOGIN=true && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

- 健康檢查：http://localhost:8000/api/health（`postgres`、`mongodb` 應為 `true`）
- API 文件：http://localhost:8000/docs

#### Step 3：啟動 Vue 3 前端（Port 5173）並登入

另開終端機，從專案根目錄執行：

macOS／Linux：

```bash
cd frontend
npm install
npm run dev
```

Windows PowerShell／CMD：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

開啟 http://localhost:5173，點 **Demo Admin Login**，以 `u_shroud` 使用 Admin／Broadcaster／Viewer。依賴已安裝時可略過安裝指令；前後端終端機須保持運行。

### 方式 C：免 Docker 離線 Mock 模式

先依方式 B 建立虛擬環境、安裝 Python 與前端依賴，但不啟動資料庫或還原資料。從專案根目錄啟動後端：

macOS／Linux：

```bash
DATA_BACKEND=mock .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Windows PowerShell：

```powershell
$env:DATA_BACKEND="mock"
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Windows CMD：

```cmd
set DATA_BACKEND=mock && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

另依方式 B 的 Step 3 啟動前端：Windows 使用 `npm.cmd run dev`，macOS／Linux 使用 `npm run dev`。開啟 http://localhost:5173，點 **Demo Admin Login**。側邊欄 **Event Simulator** 可發送 8 類模擬事件；此功能僅限 Mock，Full DB 模式回傳 `404`。

## 雙分頁併行控制展示（樂觀鎖 `409 Conflict`）

方式 B 或 C：

1. 用兩個瀏覽器分頁登入，進入 **Stream Management**。
2. 兩邊對同一個 Tag 點 **Edit**，載入相同版本。
3. 在分頁 A 修改並儲存，應成功。
4. 在未重新載入的分頁 B 儲存，應得到 `409 Conflict` 提示；載入最新版本後再試。

## 自動化測試與備份工具

從專案根目錄執行。`pytest.ini` 已設定 Python 路徑，不需另設 `PYTHONPATH`。測試可能寫入資料，請使用專用測試資料庫。

| 測試 | macOS／Linux | Windows |
|---|---|---|
| 全套（234 項） | `.venv/bin/python -m pytest -v` | `.\.venv\Scripts\python -m pytest -v` |
| 併行（8 項） | `.venv/bin/python -m pytest tests/concurrency/test_multi_client_concurrency.py -v` | `.\.venv\Scripts\python -m pytest tests/concurrency/test_multi_client_concurrency.py -v` |

全套包含 functional 131、db 87、concurrency 8、e2e 8 項；須啟動雙資料庫並準備測試資料。`tests/db` 使用固定日期，資料準備與測試設定見 [testing.md](docs/testing.md)。

免資料庫 Mock 測試（139 項）：

```bash
# macOS / Linux
DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -v
```

```powershell
# Windows PowerShell
$env:DATA_BACKEND="mock"
.\.venv\Scripts\python -m pytest tests/functional tests/e2e -v
Remove-Item Env:DATA_BACKEND
```

備份工具使用 `export` 匯出、`restore` 還原，**兩個命令擇一，不是管線**。Windows：

```powershell
.\.venv\Scripts\python scripts/backup_db.py export
# 還原會清理／覆寫資料，確認目標後才執行：
.\.venv\Scripts\python scripts/backup_db.py restore
```

macOS／Linux 將 Python 路徑換成 `.venv/bin/python`。備份檔位於 `backups/postgres_backup.sql`、`backups/mongo_backup.archive.gz`。

## 跨平台常見排解

- PowerShell 擋住 `Activate.ps1`：直接使用 `.\.venv\Scripts\python`，不需啟用腳本。
- PowerShell 擋住 `npm.ps1`：改用 `npm.cmd install`、`npm.cmd run dev`，不需調整執行政策。
- Compose 找不到設定：切到含 `docker-compose.yml` 的專案根目錄。
- PostgreSQL 本機使用 `5433`，容器內是 `5432`。
- Windows 換行由 `.gitattributes` 的 `* text=auto eol=lf` 統一。

## 技術文件索引

- [database-sql.md](docs/database-sql.md)：資料模型、索引與 Q1–Q10。
- [performance-concurrency.md](docs/performance-concurrency.md)：交易、併行控制與 12 萬筆索引比較。
- [backend.md](docs/backend.md)：API、OAuth、EventSub 與 Railway 部署。
- [frontend.md](docs/frontend.md)：頁面、角色與操作流程。
- [api-contract.md](docs/api-contract.md)：REST API 與資料格式。
- [testing.md](docs/testing.md)：測試資料、指令與驗證範圍。

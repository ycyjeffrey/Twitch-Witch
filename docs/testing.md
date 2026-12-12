# 測試

## 1. 測試目錄

| 套件 | 既有案例數 | 範圍 |
|---|---:|---|
| `tests/functional/` | 131 | API、OAuth／撤銷、身份隔離、搜尋、收藏、關鍵字、場次／標籤、HMAC／去重、追隨同步及 Mock 示範模式 |
| `tests/db/` | 87 | PostgreSQL 17 表、六種 subtype、約束／觸發器、Q1–Q10、MongoDB 聚合與種子重跑 |
| `tests/concurrency/` | 8 | 2–8 個客戶端的標籤版本、收藏、關鍵字及 Webhook 競爭 |
| `tests/e2e/` | 8 | API 工作流程、CORS，以及前端設定／元件與跨平台腳本的靜態檢查 |
| 合計 | 234 | 案例數隨程式版本變動，以 pytest 收集結果為準 |

案例數以 pytest 收集結果為準。E2E 包含 API 與靜態檢查，併行套件檢查資料正確性；效能量測見 [performance-concurrency.md](performance-concurrency.md)。

## 2. 真實資料庫測試

從專案根目錄執行；`pytest.ini` 已設定 Python 路徑，不需啟用虛擬環境腳本或另設 `PYTHONPATH`。

**測試會寫入資料，使用專用測試庫。** 全套需要 PostgreSQL 16 與 MongoDB 7。

### 準備
1. 依 [README](../README.md) 安裝 `backend/requirements.txt`。
2. 準備空的專用 PostgreSQL／MongoDB；容器須先通過 readiness 檢查。
3. 指定兩庫連線後，執行 `db/seed.py --scale medium --init-schema --apply-indexes`。`--init-schema` 只供空 schema，已有資料不得重加。
4. `tests/db` 使用固定 `2026-11-05` 資料，不加 `--base-now`。

以下連線僅示範本機專用測試庫；先確認目標，按實際位置調整。

Windows PowerShell：

```powershell
$env:DATABASE_URL="postgresql://twitch:twitch_pw@127.0.0.1:55432/twitch_witch"
$env:MONGO_URL="mongodb://127.0.0.1:57017"
$env:MONGO_DB="twitch_witch_test"
$env:DATA_BACKEND="database"

.\.venv\Scripts\python db/seed.py --scale medium --init-schema --apply-indexes
.\.venv\Scripts\python -m pytest -v
```

macOS／Linux：

```bash
export DATABASE_URL=postgresql://twitch:twitch_pw@127.0.0.1:55432/twitch_witch
export MONGO_URL=mongodb://127.0.0.1:57017
export MONGO_DB=twitch_witch_test
export DATA_BACKEND=database

.venv/bin/python db/seed.py --scale medium --init-schema --apply-indexes
.venv/bin/python -m pytest -v
```

此處不會替你建立容器；先確認連線埠與資料庫是本次測試專用資源。併行測試的實際情境見 [測試原始碼](../tests/concurrency/test_multi_client_concurrency.py)。

### 執行個別套件

```powershell
# Windows；macOS / Linux 將 Python 路徑換成 .venv/bin/python
.\.venv\Scripts\python -m pytest tests/db -v
.\.venv\Scripts\python -m pytest tests/concurrency/test_multi_client_concurrency.py -v
.\.venv\Scripts\python -m pytest --collect-only -q
```

`tests/db` 可使用 `--pg-url`、`--mongo-url`、`--mongo-db`，或 `TW_TEST_PG_URL`／`TW_TEST_MONGO_URL`／`TW_TEST_MONGO_DB`；未指定時會使用其 fixture 的環境設定／預設連線。測試與應用可能使用不同設定，執行前確認兩者指向相同的專用資料。

PostgreSQL 資料庫測試以 rollback 隔離；MongoDB fixture 建立並刪除自己的測試庫。HTTP／併行測試部分寫入會提交。

## 3. 無資料庫驗證（Mock）

執行 functional 與 e2e，共 139 項；Twitch HTTP 互動使用模擬。

macOS／Linux：

```bash
DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -v
```

Windows PowerShell：

```powershell
$env:DATA_BACKEND="mock"
.\.venv\Scripts\python -m pytest tests/functional tests/e2e -v
Remove-Item Env:DATA_BACKEND
```

Windows CMD：

```cmd
set "DATA_BACKEND=mock" && .venv\Scripts\python -m pytest tests/functional tests/e2e -v & set "DATA_BACKEND="
```

測完移除自己設定的連線／容器環境變數，避免下一次誤連。只清理本次建立的專用資源；不刪除他人容器、原資料庫或既有 Volume。

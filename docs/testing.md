# 自動化測試架構與執行指南 (`tests/`)

本專案建立四層完整的 `pytest` 自動化測試套件，涵蓋 API 功能、資料庫完整性約束與 10 組核心查詢、雙前端併行交易控制，以及前後端整合契約驗證。

---

## 1. 測試目錄總覽

| 測試套件 | 路徑 | 測試重點 | 測試數量 |
|---|---|---|---|
| **API 功能測試** | `tests/functional/` | 驗證所有 REST 端點：Dashboard、多條件訊息搜尋、`WITH RECURSIVE` 對話樹、使用者自動完成搜尋（`GET /api/users/search`）、事件發起者清單（`GET /api/events/initiators`）與事件篩選統計、匿名遮罩、收藏軟刪除、關鍵字追蹤、EventSub 同步場次查詢與自訂 Tag、EventSub HMAC-SHA256 簽章驗證／去重與直播場次生命週期（`stream.online`／`stream.offline`／`channel.update`）、已移除之手動場次端點拒絕回應、`POST /api/simulator/emit` 僅限 `DATA_BACKEND=mock` 模式開放（`DATA_BACKEND=database` 模式回傳 `404`）及 Mock TA 測試模式（`tests/functional/test_mock_ta_mode.py`）；以及嚴格每使用者／每實況主隔離（Guest 存取 `GET /api/events` 與個人／實況主端點回傳 `401`、跨使用者 `user_id`/`viewer_user_id` 與跨頻道 `broadcaster_id`/`stream-timeline/{stream_id}` 回傳 `403`）與完整 Twitch OAuth 認證／撤銷流程（基本登入不請求 EventSub scopes、簽章 `HttpOnly` `tw_session` Cookie 保存 `login_token`/`broadcaster_token`、`authorize-broadcaster` 帶 `force_verify=true`、`POST /api/auth/broadcaster/revoke` 撤銷實況主 Token 與 EventSub、`POST /api/auth/revoke` 撤銷所有 Token 並登出退回 Guest 且回傳 `twitch_connections_url`，`tests/functional/test_auth.py`） | 131 項 |
| **資料庫與核心查詢測試** | `tests/db/` | 驗證 PostgreSQL 16 共 17 張正規化資料表、六大事件子類別與匿名規則 Trigger、跨頻道複合外鍵約束、父訊息刪除 `ON DELETE SET NULL`，以及報告 10 組核心 SQL／MongoDB 查詢（Q1–Q10） | 87 項 |
| **多客戶端併行控制測試** | `tests/concurrency/` | 以 `ThreadPoolExecutor` 模擬 2～8 個前端視窗同時發送請求，驗證 `SELECT ... FOR UPDATE` Row Lock、Tag 樂觀鎖 `409 Conflict`、收藏與關鍵字原子 Upsert／唯一約束、Webhook 高併發冪等去重 | 8 項 |
| **前後端連通 E2E 測試** | `tests/e2e/` | 驗證 Vite 前端 (`localhost:5173`) CORS 預檢請求、預設 HTTP 模式設定、深色日期區間選擇器、使用者自動完成輸入框（`UserLookupInput`）與上下雙端分頁列（`SearchPagination`）、場次 Tag 篩選、三層權限（Guest 僅開放 Message Search、User、Broadcaster）角色導覽邊界、移除「Active Channel」／「Viewing As」冒用選單與正式環境前端 EventSub Simulator（並驗證後端 `POST /api/simulator/emit` 僅限 `DATA_BACKEND=mock` 模式開放，於 `DATA_BACKEND=database` 模式回傳 `404`）、**Revoke All & Disconnect** 流程、完整 7 大頁面連續操作工作流，以及跨平台 Windows／Unix 設定與備份腳本驗證 | 8 項 |

---

## 2. 一鍵執行全套測試（共 234 項，支援 Windows / macOS / Linux）

專案根目錄 `pytest.ini` 已設定 `pythonpath = . backend` 與 `testpaths = tests`，**無須在任何作業系統設定 `PYTHONPATH`**；Windows 直接呼叫 `.venv\Scripts\python -m ...` 亦可完全避開 PowerShell `Activate.ps1` 的 `ExecutionPolicy` 權限限制。

先啟動雙資料庫容器（Windows / macOS / Linux 通用）：

```bash
docker compose up -d
```

- **🍎 macOS / 🐧 Linux（`zsh` / `bash`）**：
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r backend/requirements.txt

  # 匯入種子資料 (small 約 1,500 筆秒級完成；medium 約 25,000 筆；large 約 120,000 筆)
  .venv/bin/python db/seed.py --scale medium

  # 一次跑完四大測試套件 (共 234 項測試)
  .venv/bin/python -m pytest -v
  ```

- **🪟 Windows（`PowerShell` 或 `CMD`）**：
  ```powershell
  python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r backend/requirements.txt

  # 匯入種子資料 (small / medium / large)
  .venv\Scripts\python db/seed.py --scale medium

  # 一次跑完四大測試套件 (共 234 項測試)
  .venv\Scripts\python -m pytest -v
  ```

---

## 3. 無資料庫快速驗證（Mock 模式）

若在尚未啟動 Docker 的環境下想單獨測試後端路由與前端契約：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -v
  ```

- **🪟 Windows（`PowerShell`）**：
  ```powershell
  $env:DATA_BACKEND="mock"
  .venv\Scripts\python -m pytest tests/functional tests/e2e -v
  Remove-Item Env:DATA_BACKEND
  ```

- **🪟 Windows（`CMD`）**：
  ```cmd
  set "DATA_BACKEND=mock" && .venv\Scripts\python -m pytest tests/functional tests/e2e -v & set "DATA_BACKEND="
  ```

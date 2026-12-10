# Twitch Witch — Twitch 聊天室典藏與頻道互動分析系統

> **國立臺灣大學 資料庫管理（DB115-1）期末專案**  
> 結合 **PostgreSQL 16（17 張正規化關聯表 + MVCC 交易併行控制 + `pg_trgm` 全文索引）** 與 **MongoDB 7（4 個 collections：觀眾搜尋與對話樹點閱紀錄、追隨者快照桶）** 之 Client-Server 分離全端分析平台。

---

## 1. 系統特色與架構亮點

1. **嚴格 Client-Server 分離與雙開併行控制**：
   - 前端（Vue 3 + Vite + Tailwind CSS + Chart.js）獨立運行於 `http://localhost:5173`。
   - 後端（FastAPI + `psycopg3` Connection Pool + `pymongo`）運行於 `http://localhost:8000`（內建 `/docs` 互動式 Swagger API 文件）。
   - 支援開啟 **2 個以上瀏覽器視窗** 同時操作，透過 PostgreSQL `SELECT ... FOR UPDATE` 列級鎖、樂觀鎖（`expected_updated_at`）與 `ON CONFLICT` 原子交易防止 Lost Update 與 Race Condition。
2. **雙資料庫混合架構（RDBMS + NoSQL）**：
   - **PostgreSQL 16**：17 張正規化關聯表，儲存使用者、直播場次、自訂標籤（`tag` + `stream_tag` 複合外鍵確保同頻道一致性）、事件超類別與 6 大子類別表、`WITH RECURSIVE` 多層對話樹、收藏與追蹤關鍵字，以及實況主 OAuth Token 與追隨者同步／每日變化紀錄（`broadcaster_oauth_token`、`follower_sync_run`、`follower_daily_change`）。
   - **MongoDB 7**：4 個 collections，即時記錄使用者搜尋關鍵字（`search_logs`）與展開對話樹行為（`thread_view_logs`），以 Aggregation Pipeline 驅動「熱門回顧話題與對話串」分析，並透過 `follower_snapshot_meta` 與 `follower_snapshot_buckets` 儲存追隨者快照與差異比對資料。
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
  >
  > 📅 **Demo / 評分展示日期定位（`--base-now`）**：預設不加參數時，`db/seed.py` 會固定以 `2026-11-05` 為基準日（以確保 `tests/db/` 測試結果完全可重現）。若為現場 Demo 或助教評分，建議加上 `--base-now`（例如 `.venv/bin/python db/seed.py --scale medium --base-now` 或 Windows 的 `.venv\Scripts\python db/seed.py --scale medium --base-now`），讓 7d / 15d / 30d 的 Dashboard 與 Analytics 圖表皆以**當日**為基準自動填入近期資料。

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
>
> 🔑 **Full DB Mode 助教／免 OAuth 示範登入（`ENABLE_DEV_LOGIN=true`）**：正式環境預設 `ENABLE_DEV_LOGIN=false`。若助教或展示環境未設定 Twitch OAuth 憑證，但希望直接連線**真實 PostgreSQL + MongoDB** 解鎖 Broadcaster / Viewer / Admin 全功能並操作雙分頁併行展示，啟動後端時加上 `ENABLE_DEV_LOGIN=true` 即可於側邊欄顯示 **Demo Admin Login（示範管理員登入）** 按鈕：
> - **🍎 macOS / 🐧 Linux（`zsh` / `bash`）**：
>   ```bash
>   ENABLE_DEV_LOGIN=true .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
>   ```
> - **🪟 Windows PowerShell**：
>   ```powershell
>   $env:ENABLE_DEV_LOGIN="true"; .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
>   ```
> - **🪟 Windows CMD**：
>   ```cmd
>   set ENABLE_DEV_LOGIN=true && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
>   ```

- 健康檢查：`http://localhost:8000/api/health`（確認 `postgres: true, mongodb: true`）
- 互動式 API 文件：`http://localhost:8000/docs`

### Step 3：啟動 Vue 3 前端介面（Port 5173 — Windows / macOS / Linux 指令相同）

於專案根目錄另開第二個終端機視窗：

```bash
cd frontend
npm install
npm run dev
```

打開瀏覽器前往 **`http://localhost:5173`** 即可開始使用（採用嚴格每使用者／每實況主隔離之三層權限模型，沿用既有 `users.is_broadcaster` 欄位、零資料庫 Schema 變動）：
- **Tier 1 — 未登入訪客（Guest）**：**僅開放唯讀 Message Search**（`GET /api/messages`、`GET /api/messages/{id}/thread`，不提供書籤收藏；`Event Search`、`Collections`、`Keyword Tracking` 與所有實況主頁面皆須登入，未登入存取回傳 `401`）。
- **Tier 2 — 一般登入使用者（User，`is_broadcaster = FALSE`）**：點擊側邊欄底部的 **Login with Twitch** 完成基本 OAuth 登入（**不請求任何 EventSub 權限**），立即解鎖 **Event Search**（嚴格限定本人發起之事件 `user_id == me`）、**Collections**（本人 `user_id`）、**Keyword Tracking**（本人 `user_id`）與搜尋頁書籤收藏，並在側邊欄顯示 **Authorize Broadcaster** 按鈕；傳入他人 `user_id`／`viewer_user_id` 一律回傳 `403`。
- **Tier 3 — 已授權實況主（Broadcaster，`is_broadcaster = TRUE`）**：點擊 **Authorize Broadcaster**（帶 `force_verify=true` 確保每次重新授權皆由 Twitch 再次確認）授權 EventSub 權限，即設定 `users.is_broadcaster = TRUE`、解鎖 **Dashboard**、**Broadcaster Event Search**（僅限自身頻道）、**Analytics**（含 `stream-timeline/{stream_id}` 頻道所有權檢查）與 **Stream Management / Tags**，所有實況主端點皆嚴格綁定本人 `broadcaster_id == me`（跨頻道存取回傳 `403`），前端亦不提供任何「Active Channel」或「Viewing As」身分切換／冒用下拉選單。後續重新登入會保留 `is_broadcaster = TRUE` 無須重複授權；可隨時撤銷實況主授權（`POST /api/auth/broadcaster/revoke`，透過 Twitch OAuth2 Revoke 撤銷實況主 Token 並退回 User）、完全撤銷並斷線（`POST /api/auth/revoke`，撤銷所有持有的 Twitch Token 並登出退回 Guest）或一般登出（`POST /api/auth/logout`）。

### Mock Mode（TA / Demo Quick Start — 免 Docker、免 Twitch OAuth 一鍵體驗）

若助教或展示環境不方便啟動 PostgreSQL / MongoDB 或設定 Twitch OAuth，可改以 `DATA_BACKEND=mock` 啟動後端（內建記憶體種子資料）：

> 💡 **助教提醒**：若跳過上方 Step 1（Docker 與資料庫初始化），仍須先建立 `.venv` 並安裝後端相依套件（`pip install -r backend/requirements.txt`），以及在 `frontend/` 目錄執行 `npm install` 安裝前端套件。

- **🍎 macOS / 🐧 Linux（`zsh` / `bash`）**：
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

啟動前端後造訪 `http://localhost:5173`，即自動啟用兩項 **Mock 快速展示工具**（於 `DATA_BACKEND=database` 正式模式下預設皆嚴格回傳 `404` 並停用預設管理員身分；若僅需於真實雙資料庫模式啟用示範登入，請見上方 Step 2 的 `ENABLE_DEV_LOGIN=true`）：
- **一鍵 Demo Admin 登入（`u_shroud`）**：點擊側邊欄的 **Demo Admin Login**（中文：**示範管理員登入**，呼叫 `POST /api/auth/mock/login`，於 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 時啟用），無須 Twitch OAuth 即可直接以管理員暨實況主身分（`is_admin: true`、`is_broadcaster: true`）瀏覽 Dashboard、Analytics、Stream Management 與 Admin 跨頻道檢視頁面。
- **側邊欄 Event Simulator 抽屜**：點擊側邊欄的 **Event Simulator**（呼叫 `POST /api/simulator/emit`，**嚴格限定 `DATA_BACKEND=mock` 模式**），可即時發送全部 8 類 EventSub 事件（`channel.chat.message` 含回覆串、`channel.follow`、`channel.subscribe`、`channel.subscription.end`、`channel.subscription.gift`、`channel.cheer`、`stream.online`、`stream.offline`），立即觀察訊息搜尋、事件列表、儀表板統計與場次狀態更新。

---

## 3. 三層權限模型、嚴格身分隔離、完整 OAuth 撤銷與 Railway 公開 HTTPS 部署

Twitch Witch 採用 **嚴格每使用者／每實況主隔離之三層權限模型（Guest / User / Broadcaster）**，並搭配與 **VGen / StreamElements** 相同的 **「站台維運者（Site Operator） vs. 造訪使用者／實況主（Visiting Users & Streamers）」** 設計（完全沿用既有 `users.is_broadcaster` 欄位，無須修改資料庫 Schema）：

- **造訪使用者與實況主（End Users & Visiting Streamers）**：**零設定、免填任何環境變數或金鑰**，且前端側邊欄無任何「Active Channel」或「Viewing As」身分切換下拉選單，操作身分完全由目前登入之 Twitch 帳號決定。
  - **Tier 1 — Guest（未登入）**：免登入僅可唯讀查詢 **Message Search**（`GET /api/messages`、`GET /api/messages/{id}/thread`，無書籤收藏）。`GET /api/events`、個人收藏、關鍵字追蹤與所有實況主端點皆需登入（回傳 `401`）。
  - **Tier 2 — User（一般登入，`is_broadcaster = FALSE`）**：點擊側邊欄 **Login with Twitch**（`GET /api/auth/twitch/login`），預設不請求任何 EventSub 權限（`TWITCH_LOGIN_SCOPES` 預設為空字串 `""`），登入後以簽章 `HttpOnly` `tw_session` Cookie 安全保存 `login_token`（前端 JS 無法讀取），解鎖 **Event Search**（僅本人發起事件 `user_id == me`）、**Collections**（本人 `user_id`）、**Keyword Tracking**（本人 `user_id`）與書籤收藏；傳入他人 `user_id`／`viewer_user_id` 回傳 `403`。
  - **Tier 3 — Broadcaster（實況主授權，`is_broadcaster = TRUE`）**：登入後點擊 **Authorize Broadcaster**（`GET /api/auth/twitch/authorize-broadcaster`，自動附帶 `force_verify=true` 強制 Twitch 重新顯示授權確認頁），請求 EventSub 權限（`TWITCH_BROADCASTER_SCOPES`，預設 `user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read`），於 `tw_session` Cookie 額外保存 `broadcaster_token`、寫入 `users.is_broadcaster = TRUE` 並於公開 HTTPS 環境自動為該頻道註冊 9 類即時 EventSub Webhook 訂閱（涵蓋聊天、追隨、訂閱、贈訂、小奇點，以及自動建立／結束／更新直播場次的 `stream.online`、`stream.offline`、`channel.update`）；解鎖 **Dashboard**、**Broadcaster Event Search**、**Analytics**（含 `stream-timeline/{stream_id}` 頻道所有權檢查）與 **Stream Management / Tags**，且嚴格限制只能操作本人 `broadcaster_id == me`（跨頻道回傳 `403`）。後續再次登入會保留 `is_broadcaster = TRUE`，無須重複授權。
  - **完整 Twitch OAuth 撤銷與登出**：
    - `POST /api/auth/broadcaster/revoke`（**Revoke Broadcaster**）：呼叫 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷 `broadcaster_token`、盡力（best-effort）刪除 EventSub Webhook 訂閱、將 `users.is_broadcaster` 設回 `FALSE`，保留基本登入狀態（退回 Tier 2 User），並回傳 `twitch_connections_url`（`https://www.twitch.tv/settings/connections`）。
    - `POST /api/auth/revoke`（**Revoke All & Disconnect**）：呼叫 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷目前持有的**所有** OAuth Token（`broadcaster_token` 與 `login_token`）、若為實況主則一併取消 EventSub 訂閱並將 `is_broadcaster` 設為 `FALSE`、清除 `tw_session` Cookie（登出退回 Tier 1 Guest），並回傳 `twitch_connections_url: "https://www.twitch.tv/settings/connections"`。
    - `POST /api/auth/logout`（**Logout**）：清除 `tw_session` Cookie，同時鎖定 Broadcaster 與 User 專屬功能退回 Guest 層級。
- **站台維運者（Site Operator）**：僅需於 [Twitch Developer Console](https://dev.twitch.tv/console/apps) 註冊 **一個** Twitch OAuth App，即可服務所有前來登入的使用者與實況主。

### 3.1 Railway 單服務公開 HTTPS 部署（推薦）

根目錄提供多階段建置 `Dockerfile`（Stage 1 編譯 Vue 3 SPA，Stage 2 由 FastAPI 同時提供 `/api/*` 與同源前端靜態資源），部署至 Railway 後即具備正式公開 HTTPS 網域與即時 EventSub 接收能力：

1. 在 Railway 建立專案，新增 **PostgreSQL** 與 **MongoDB** 服務，並匯入 `db/schema.sql`、`db/indexes.sql`（PostgreSQL）與 `db/mongo_init.js`（MongoDB）。
2. 新增從本 Git 儲存庫建置的 Web Service（Railway 自動偵測根目錄 `Dockerfile`），於 Networking 產生公開 HTTPS 網域（例如 `https://<your-railway-domain>`）。
3. 前往 [Twitch Developer Console](https://dev.twitch.tv/console/apps) 註冊應用程式，將 **OAuth Redirect URLs** 設為：
   ```text
   https://<your-railway-domain>/api/auth/twitch/callback
   ```
4. 在 Railway Web Service 的 **Variables** 設定以下 5 個必要環境變數：
   ```dotenv
   TWITCH_CLIENT_ID=你的_Client_ID
   TWITCH_CLIENT_SECRET=你的_Client_Secret
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   MONGO_URL=${{MongoDB.MONGO_URL}}
   AUTH_SECRET=<高強度隨機字串>
   ```
   > 💡 `TWITCH_REDIRECT_URI`、`FRONTEND_URL`、`EVENTSUB_CALLBACK_URL`（`https://<your-railway-domain>/api/webhooks/eventsub`）與 `TWITCH_WEBHOOK_SECRET` 均會於 Railway 環境自動推導，無須手動設定（需要自訂網域時才選用覆寫）；`TWITCH_LOGIN_SCOPES` 預設為空、`TWITCH_BROADCASTER_SCOPES` 預設為 6 項 EventSub 權限（`user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read`，亦相容舊版 `TWITCH_OAUTH_SCOPES` 退回）。
5. 部署完成後，使用者造訪 `https://<your-railway-domain>` 點擊 **Login with Twitch** 即進入 User 層級；點擊 **Authorize Broadcaster** 授權 `user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read` 後，系統會在 HTTPS 環境自動向 Twitch 註冊 9 類 EventSub Webhook 訂閱（包含聊天／互動事件與自動同步直播場次的 `stream.online`、`stream.offline`、`channel.update`；亦可由已授權實況主隨時呼叫 `POST /api/auth/eventsub/sync` 重新同步；未登入回傳 `401`、未授權實況主回傳 `403`），且只要設定了 `TWITCH_WEBHOOK_SECRET`、Twitch OAuth 憑證（`TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET`）或 `PUBLIC_BASE_URL` 任一項，`POST /api/webhooks/eventsub` 即會強制驗證 **HMAC-SHA256 簽章**（未手動指定 `TWITCH_WEBHOOK_SECRET` 時自動退回使用由 `AUTH_SECRET` 衍生之密鑰）並處理 `revocation` 撤銷通知。

### 3.2 本機開發啟用 Twitch OAuth 2.0 登入

若僅於本機測試登入流程（未設定時仍可透過 Guest 層級唯讀瀏覽 **Message Search**）：

1. 於 [Twitch Developer Console](https://dev.twitch.tv/console/apps) 將 **OAuth Redirect URLs** 加入 `http://localhost:8000/api/auth/twitch/callback`。
2. 於專案根目錄複製 `.env.example` 為 `.env`（`backend/app/config.py` 會以 `load_dotenv(override=False)` 自動載入，程序環境變數仍保有最高優先權），並填入：
   ```dotenv
   TWITCH_CLIENT_ID=你的_Client_ID
   TWITCH_CLIENT_SECRET=你的_Client_Secret
   TWITCH_REDIRECT_URI=http://localhost:8000/api/auth/twitch/callback
   FRONTEND_URL=http://localhost:5173
   ```
3. 重新啟動 FastAPI 後端，回到 `http://localhost:5173` 點擊側邊欄底部的 **Login with Twitch** 進入 User 層級（新使用者 `is_broadcaster = FALSE`，簽發 `tw_session` HttpOnly Cookie）；若要測試實況主功能，再點擊側邊欄的 **Authorize Broadcaster** 即可將 `users.is_broadcaster` 設為 `TRUE` 並解鎖實況主介面（本機 `http://localhost` 無法接收 Twitch 外部 HTTPS EventSub 推播，正式即時訂閱請部署至 Railway HTTPS）。

---

## 4. 如何展示「雙前端視窗同步與併行控制」

1. 開啟兩個瀏覽器視窗 **Tab A** 與 **Tab B**，皆連向 `http://localhost:5173`，透過側邊欄底部的 **Login with Twitch** + **Authorize Broadcaster** 登入（或於 Full DB 模式搭配 `ENABLE_DEV_LOGIN=true`／Mock 模式點擊 **Demo Admin Login（示範管理員登入）**）以解鎖實況主管理介面。
2. **即時事件寫入與跨視窗同步展示**：直接透過簽章之 EventSub Webhook 端點（`POST /api/webhooks/eventsub`）以 `curl`／Python 腳本或 Twitch CLI 送入新聊天訊息或 Bits 事件通知（當設定了 `TWITCH_WEBHOOK_SECRET`、Twitch OAuth 憑證或 `PUBLIC_BASE_URL` 時需附上有效的 `Twitch-Eventsub-Message-Signature` HMAC-SHA256 簽章標頭），隨後於 Tab A／Tab B 點擊 `Sync` 或重新整理，即可看到最新聊天訊息、儀表板統計與事件列表同步更新。
3. **併行交易保護展示（樂觀鎖 `409 Conflict`）**：在 Tab A 與 Tab B 皆開啟 `Stream Management` 頁面並對**同一個自訂 Tag** 點擊 **Edit（編輯）** 展開行內編輯表單；先在 Tab A 修改名稱或說明並儲存（成功 `200`，後端更新 `updated_at`），接著在尚未重新整理的 Tab B 以舊版 `expected_updated_at` 送出儲存，即可直接於前端觀察到 **`409 Conflict` 樂觀鎖衝突警示橫幅／Toast（並提示重新載入最新版本後重試）**，絕不發生 Lost Update。亦可執行多客戶端併發測試腳本，直接驗證多執行緒同時修改同一 Tag 與重複寫入事件時由樂觀鎖與 PostgreSQL `SELECT ... FOR UPDATE` 攔截衝突：
   - **🍎 macOS / 🐧 Linux**：`.venv/bin/python -m pytest tests/concurrency/test_multi_client_concurrency.py -v`
   - **🪟 Windows（`PowerShell` / `CMD`）**：`.venv\Scripts\python -m pytest tests/concurrency/test_multi_client_concurrency.py -v`

---

## 5. 一鍵執行全套自動化測試（233 項測試）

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

全套共 **233 項測試**，包含：
- `tests/functional/`：130 項 REST API 業務邏輯測試
- `tests/db/`：87 項資料表約束、Trigger 與 Q1–Q10 核心查詢測試
- `tests/concurrency/`：8 項多客戶端併發交易隔離與鎖定測試
- `tests/e2e/`：8 項前後端連通、角色導覽邊界、全頁面工作流與跨平台 Windows / Unix 支援測試

---

## 6. 資料庫備份匯出與還原（跨平台工具）

本儲存庫已隨附完整雙資料庫備份檔 **`backups/postgres_backup.sql`**（`medium` 規模、25,000 筆事件）與 **`backups/mongo_backup.archive.gz`**，助教與組員免重新執行 Seed 即可一鍵還原展示環境。專案提供跨平台 Python 腳本 `scripts/backup_db.py`（支援 Windows PowerShell / CMD、macOS 與 Linux，直接以二進位串流匯出與還原 PostgreSQL SQL Dump 及 MongoDB Archive 至 `backups/`，完全避免 Windows Shell 編碼損毀），同時保留 `scripts/backup_db.sh` 供 Unix 環境選用：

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

## 7. 跨平台常見問題排解（Windows / macOS / Linux Troubleshooting）

1. **Windows PowerShell 出現 `Activate.ps1 cannot be loaded because running scripts is disabled`**：直接使用本文件提供的 `.venv\Scripts\python -m ...` 指令即可完全繞過，無須修改系統 `ExecutionPolicy`。
2. **Windows 出現 `PYTHONPATH=backend is not recognized`**：本專案已改用 `--app-dir backend` 與 `pytest.ini`，請勿在 PowerShell / CMD 前綴 Bash 環境變數語法。
3. **Windows 換行符號（CRLF vs. LF）**：專案根目錄 `.gitattributes` 已鎖定 `* text=auto eol=lf`，確保 Docker 掛載 `db/*.sql` 與 `db/mongo_init.js` 不受 `\r\n` 影響；若為舊有 clone，可執行 `git add --renormalize .` 或重新 `git clone`。
4. **連接埠衝突或 Docker 未啟動**：確認 Docker Desktop 顯示 Running；預設 PostgreSQL 使用本機 `5433` 避開系統內建 `5432`。

---

## 8. 專案目錄與技術文件索引（期末報告直接取用）

- [`docs/api-contract.md`](docs/api-contract.md)：前後端與資料庫共用 REST API 與 JSON 契約規格
- [`docs/frontend.md`](docs/frontend.md)：Vue 3 元件架構與 Figma 7 大畫面對應說明
- [`docs/backend.md`](docs/backend.md)：FastAPI 路由模組、Twitch OAuth 2.0 認證與 EventSub Webhook 冪等去重設計
- [`docs/database-sql.md`](docs/database-sql.md)：PostgreSQL 17 張表 Schema、MongoDB 4 個 collections、助教回饋修正對照與 **10 組核心 SQL／MongoDB 查詢詳解**
- [`docs/performance-concurrency.md`](docs/performance-concurrency.md)：MVCC／Row Lock 併行控制設計與 **12 萬筆資料 `EXPLAIN ANALYZE` 建索引前後實測比較**
- [`docs/testing.md`](docs/testing.md)：四層自動化測試說明與壓測指令

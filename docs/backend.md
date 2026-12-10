# Twitch Witch 後端

## 架構與啟動

以 [`api-contract.md`](api-contract.md) 為 API 契約，使用 FastAPI、Pydantic v2 與可替換的 Repository。預設使用 PostgreSQL／MongoDB；明確設定 `DATA_BACKEND=mock` 可使用重新啟動即重設的記憶體展示資料。

```text
backend/
├── requirements.txt
└── app/
    ├── main.py                 # FastAPI、CORS、健康檢查及統一錯誤回應
    ├── config.py               # 環境變數設定（支援 .env 與程序環境變數覆寫）
    ├── db.py                   # Thread-safe PG pool／Mongo client 與 shutdown
    ├── deps.py                 # get_repo() 與三層身分／Admin 唯讀檢視依賴（OptionalUser、CurrentUser、CurrentBroadcaster、CurrentAdmin、CurrentBroadcasterOrAdmin、ensure_self_user、ensure_self_broadcaster、ensure_broadcaster_read_access）
    ├── schemas.py              # 請求／回應型別與 OpenAPI 規格
    ├── repositories/
    │   ├── base.py             # Repository Protocol 與領域錯誤
    │   ├── mock_repo.py        # 範例資料、查詢、寫入、分析與 reset()
    │   └── db_repo.py          # Native SQL、Mongo aggregation、交易與 row lock
    └── routers/
        ├── auth.py             # Twitch OAuth 2.0 登入與 signed HttpOnly cookie session
        ├── admin.py            # Admin 專屬端點（GET /api/admin/broadcasters）
        ├── users.py
        ├── dashboard.py
        ├── messages.py
        ├── events.py
        ├── collections.py
        ├── keywords.py
        ├── streams.py
        ├── analytics.py
        └── webhooks.py
tests/functional/              # 僅透過 HTTP 驗證功能
tests/concurrency/             # 真實 DB、多客戶端競爭及持久化驗證
```

在此工作樹根目錄執行（Python 3.10 以上；透過 `--app-dir backend` 載入模組，Windows／macOS／Linux 皆無須設定 `PYTHONPATH`，Windows 亦免執行 `Activate.ps1`）：

- **🍎 macOS / 🐧 Linux（Mock 離線展示模式）**：
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install -r backend/requirements.txt
  DATA_BACKEND=mock .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

- **🪟 Windows（`PowerShell` — Mock 離線展示模式）**：
  ```powershell
  python -m venv .venv
  .venv\Scripts\python -m pip install -r backend/requirements.txt
  try { $env:DATA_BACKEND="mock"; .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000 } finally { Remove-Item Env:DATA_BACKEND -ErrorAction SilentlyContinue }
  ```
  > 💡 Windows `CMD` 可改用：`set "DATA_BACKEND=mock" && .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000 & set "DATA_BACKEND="`。

開啟 **http://localhost:8000/docs**，即可用 Swagger UI 的 **Try it out** 操作所有端點。OpenAPI JSON 位於 `/openapi.json`；API 路徑統一以 `/api` 開頭。

### 設定

`backend/app/config.py` 啟動時會以 `load_dotenv(override=False)` 載入專案根目錄的 `.env`（**程序環境變數永遠優先於 `.env`**），同時內建與 `docker-compose.yml` 一致的預設連線值，因此若不啟用 Twitch OAuth 登入，無須建立 `.env` 即可直接啟動：

| 變數 | 預設值／用途 |
|---|---|
| `DATA_BACKEND` | `database`；`db` 為同義值，`mock` 為離線展示 |
| `ENABLE_DEV_LOGIN` | `false`；設為 `true` 時允許於 `DATA_BACKEND=database` 模式下透過 `POST /api/auth/mock/login` 一鍵登入示範管理員（`u_shroud`）並於 `GET /api/auth/me` 回傳 `dev_login_enabled: true`，供無 Twitch OAuth 憑證之助教／本機展示使用（正式環境務必維持預設 `false`） |
| `DATABASE_URL` | `postgresql://twitch:twitch_pw@localhost:5433/twitch_witch`（對應 `docker-compose.yml` 預設埠；未設定或空字串時自動套用） |
| `MONGO_URL` | `mongodb://localhost:27017`（對應 `docker-compose.yml` 預設埠；未設定或空字串時自動套用） |
| `MONGO_DB` | `twitch_witch` |
| `TWITCH_CLIENT_ID` | 空字串；Twitch Developer App Client ID（僅由站台維運者設定一次，與 Secret 皆填寫時啟用 OAuth 登入與 EventSub 訂閱） |
| `TWITCH_CLIENT_SECRET` | 空字串；Twitch Developer App Client Secret |
| `TWITCH_REDIRECT_URI` | 本機預設 `http://localhost:8000/api/auth/twitch/callback`；於 Railway 環境自動推導為 `https://<RAILWAY_PUBLIC_DOMAIN>/api/auth/twitch/callback`（選用覆寫） |
| `TWITCH_LOGIN_SCOPES` | 空字串 `""`；Tier 2 一般登入（`GET /api/auth/twitch/login`）請求之 OAuth Scopes，預設不請求任何 EventSub 權限 |
| `TWITCH_BROADCASTER_SCOPES` | `user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read`；Tier 3 實況主授權（`GET /api/auth/twitch/authorize-broadcaster`）請求之 EventSub 權限（未設定時會退回讀取舊版 `TWITCH_OAUTH_SCOPES`） |
| `FRONTEND_URL` | 本機預設 `http://localhost:5173`；於 Railway 環境自動推導為 `https://<RAILWAY_PUBLIC_DOMAIN>`（選用覆寫） |
| `EVENTSUB_CALLBACK_URL` | 本機預設空字串；於 Railway 環境自動推導為 `https://<RAILWAY_PUBLIC_DOMAIN>/api/webhooks/eventsub`（僅公開 `https://` 網址時於實況主授權後自動註冊 9 類 EventSub 訂閱） |
| `TWITCH_WEBHOOK_SECRET` | EventSub Webhook HMAC-SHA256 驗證金鑰；只要設定 `TWITCH_WEBHOOK_SECRET`、`TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET` 或 `PUBLIC_BASE_URL` 任一項，即自動強制驗證 EventSub HMAC-SHA256 簽章（未手動指定時自動退回使用由 `AUTH_SECRET` 衍生之金鑰） |
| `AUTH_SECRET` | `twitch-witch-dev-secret-change-in-prod`（簽署 `tw_session`／`tw_oauth_state` Cookie 的 HMAC 金鑰；正式環境務必設為高強度隨機字串） |
| `TOKEN_ENCRYPTION_KEY` | 空字串；加密儲存於 `broadcaster_oauth_token` 之 Twitch `access_token`／`refresh_token` 的 Fernet 金鑰（接受標準 32-byte urlsafe base64 Fernet key 或任意高強度密語；未設定時自動由 `AUTH_SECRET` 透過 SHA-256 衍生） |
| `CRON_SECRET` | 空字串；保護排程端點 `POST /api/cron/sync-followers` 的共享密鑰（透過 `X-Cron-Secret` 或 `Authorization: Bearer <secret>` 驗證；未設定時回傳 `503`） |
| `ADMIN_TWITCH_LOGINS` | 空字串；逗號分隔之站台管理員 Twitch 帳號 login 白名單（不分大小寫），符合者 `GET /api/auth/me` 回傳 `is_admin: true` 並解鎖 Admin 唯讀檢視介面 |
| `ADMIN_USER_IDS` | 空字串；逗號分隔之站台管理員 Twitch `user_id` 白名單，與 `ADMIN_TWITCH_LOGINS` 採聯集判定 |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173`（逗號分隔；自動包含 `FRONTEND_URL`；攜帶 Cookie 憑證的跨來源請求必須明確指定允許 Origin，若設為萬用字元 `*` 則自動停用 `allow_credentials`） |

### 單容器 SPA 靜態檔案託管與 Railway 部署

- `backend/app/main.py` 啟動時會檢查 `<repo>/frontend/dist/index.html` 是否存在：
  - **存在（例如根目錄 `Dockerfile` 建置出的 Railway 單服務容器）**：自動掛載 `/assets` 靜態目錄，並於所有 `/api/*` 路由之後註冊 SPA catch-all 路由（安全限制於 `frontend/dist` 內防止路徑穿越；未知 `/api/*` 路徑仍回傳標準 `404` JSON，且 `/docs`、`/redoc`、`/openapi.json` 維持正常）。
  - **不存在（本機僅啟動後端開發／執行 pytest）**：不掛載任何額外靜態路由，對本機開發與測試零影響。
- **站台維運者 vs. 造訪使用者／實況主（嚴格身分隔離之三層權限模型）**：站台維運者在 Railway 設定一次 `TWITCH_CLIENT_ID`、`TWITCH_CLIENT_SECRET`、`DATABASE_URL`、`MONGO_URL`、`AUTH_SECRET` 並在 Twitch Developer Console 加入 `https://<your-railway-domain>/api/auth/twitch/callback` 後，任何造訪的使用者皆無須設定任何環境變數：未登入為 Tier 1 Guest（僅唯讀 **Message Search**，`GET /api/events` 回傳 `401`）；點擊 **Login with Twitch** 進入 Tier 2 User（不請求 EventSub 權限，於簽章 `HttpOnly` `tw_session` Cookie 保存 `login_token`，嚴格限定存取本人 `user_id == me` 之 Event Search、Collections、Keyword Tracking，沿用既有 `users.is_broadcaster` 欄位、零 Schema 變動）；點擊 **Authorize Broadcaster**（固定帶 `force_verify=true`）進入 Tier 3 Broadcaster（於 `tw_session` 保存 `broadcaster_token`、設定 `is_broadcaster = TRUE`、解鎖嚴格限定本人 `broadcaster_id == me` 之實況主功能，並於 HTTPS 自動訂閱 9 類 EventSub Webhook）。撤銷端點 `POST /api/auth/broadcaster/revoke` 與 `POST /api/auth/revoke` 皆會呼叫 Twitch `POST https://id.twitch.tv/oauth2/revoke` 實際撤銷 OAuth Token 並回傳 `twitch_connections_url`。

Mock 模式的健康檢查回傳 `{"status":"ok","mode":"mock","postgres":true,"mongodb":true}`；兩個布林欄位代表模擬儲存層可用，**不是實體資料庫連線驗證**。DB 模式分別執行 PostgreSQL `SELECT 1` 與 MongoDB `ping`，任一失效時 `status:"degraded"`，不會偷偷退回 mock。資料端點連線失敗回傳 `503`。

若使用專案根目錄 `docker compose up -d` 啟動預設容器，直接執行下列指令即可連接真實雙資料庫（免額外指定環境變數）：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows（`PowerShell` / `CMD`）**：
  ```powershell
  .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

真實資料庫的獨立容器建置、測試與實測計畫見 [`performance-concurrency.md`](performance-concurrency.md)。若連向自訂連接埠（例如獨立測試容器 `55432`／`57017`），先對空庫載入 `schema.sql`、Seed 與 `indexes.sql`，再覆寫環境變數啟動：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  DATA_BACKEND=database \
  DATABASE_URL=postgresql://twitch:twitch_pw@localhost:55432/twitch_witch \
  MONGO_URL=mongodb://localhost:57017 MONGO_DB=twitch_witch \
  .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **🪟 Windows（`PowerShell`）**：
  ```powershell
  $env:DATA_BACKEND="database"
  $env:DATABASE_URL="postgresql://twitch:twitch_pw@localhost:55432/twitch_witch"
  $env:MONGO_URL="mongodb://localhost:57017"
  $env:MONGO_DB="twitch_witch"
  .venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```

若沿用早期未含 `twitch_chat_message_id` 欄位的既有資料庫，請先備份，再執行以下相容性 DDL（無須重跑整份 schema）：

```sql
ALTER TABLE message_event
ADD COLUMN IF NOT EXISTS twitch_chat_message_id VARCHAR(128) UNIQUE;
```

舊訊息的 `message_id` 退回 `event_id`；原始聊天 UUID 無法從舊通知 ID 推回。新的 EventSub 通知與 Seed 都會保存明確聊天 ID。

## API 摘要

以下路徑均需加上 `/api`；詳細欄位請參閱契約與 `/docs`。PostgreSQL 實作中所有實體識別碼（`event_id`、`stream_id`、`tag_id`、`keyword_id`）皆為 `VARCHAR(64)` 字串。

| 方法 | 路徑 | 功能／主要參數 |
|---|---|---|
| GET | `/health`、`/users` | 健康狀態、平台使用者清單（含 `profile_image_url`） |
| GET | `/users/search` | 使用者自動完成搜尋（`q`、`scope=broadcaster\|chatter\|initiator`、`broadcaster_id`、`limit`；`scope=initiator` 需登入並驗證實況主／Admin 讀取權限） |
| GET | `/auth/me` | 檢查 `tw_session` Cookie，回傳 `{authenticated, user, twitch_configured, is_admin, mock_mode, dev_login_enabled}`（`dev_login_enabled` 於 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 時為 `true`）；若為已授權實況主，另回傳 `missing_broadcaster_scopes`（比對 `broadcaster_oauth_token.granted_scopes` 與 `TWITCH_BROADCASTER_SCOPES`） |
| POST | `/auth/mock/login` | **限 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true`**（其餘情況回傳 `404`）；一鍵以示範管理員兼實況主（`u_shroud`）身分簽發 `tw_session` Cookie 供快速展示與助教測試（註：`POST /simulator/emit` 仍嚴格限定 `DATA_BACKEND=mock`） |
| GET | `/admin/broadcasters` | Admin 白名單專屬（`401`/`403`）；列出所有已授權實況主、OAuth Token 健康狀態、缺漏 Scopes 與事件／場次統計；Admin 並可唯讀跨頻道存取所有實況主 GET 端點（寫入端點仍嚴格限定本人） |
| POST | `/admin/sync-followers` | Admin 白名單專屬（`401`/`403`）；手動觸發全站或單一實況主（選填 `broadcaster_id`）之每日追隨者快照同步與增減計算 |
| POST | `/cron/sync-followers` | 排程觸發全站或單一實況主（選填 `broadcaster_id`）之每日追隨者同步；須以 `X-Cron-Secret` 或 `Authorization: Bearer` 通過 `CRON_SECRET` 驗證（未設定回傳 `503`、密鑰錯誤回傳 `401`） |
| GET | `/auth/twitch/login` | Tier 2 基本登入：設定 `tw_oauth_state`（`intent=login`）並 `302` 導向 Twitch OAuth（使用 `TWITCH_LOGIN_SCOPES`，預設空字串） |
| GET | `/auth/twitch/authorize-broadcaster` | Tier 3 實況主授權：須已登入（否則導向 `?auth_error=login_required`），設定 `tw_oauth_state`（`intent=broadcaster_authorize`），固定帶入 `force_verify=true` 並請求 `TWITCH_BROADCASTER_SCOPES` |
| GET | `/auth/twitch/callback` | 交換 code（取得 `access_token`、`refresh_token`、`expires_in`、`scope`）、查詢 Helix 使用者、簽發簽章 `HttpOnly` `tw_session` Cookie：`login` 保留既有 `is_broadcaster`（新使用者 `FALSE`）；`broadcaster_authorize` 設 `is_broadcaster = TRUE`、將 Fernet 加密後之 access/refresh token 與 `granted_scopes` 寫入 `broadcaster_oauth_token`（供 v2 背景排程自動換發），並於 HTTPS 自動註冊 9 類 EventSub 訂閱 |
| POST | `/auth/broadcaster/revoke` | 需已登入（`401`）；透過 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷 `broadcaster_token`（含 DB 備援解密 token）、刪除 `broadcaster_oauth_token` 紀錄與 EventSub Webhook、將 `is_broadcaster` 設回 `FALSE`，保留基本登入（退回 User 層級）並回傳 `twitch_connections_url` |
| POST | `/auth/revoke` | 需已登入（`401`）；透過 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷所有持有的 OAuth Token（`broadcaster_token`、`login_token` 與 DB 備援 token）、刪除 `broadcaster_oauth_token` 紀錄、若為實況主則取消 EventSub 訂閱並設 `is_broadcaster = FALSE`、清除 `tw_session` Cookie（登出退回 Guest）並回傳 `twitch_connections_url` |
| POST | `/auth/eventsub/sync` | 同時要求已登入（`401`）與 `is_broadcaster = TRUE`（`403`）；手動為實況主頻道檢查並補建 9 類 EventSub Webhook 訂閱 |
| POST | `/auth/logout` | 清除 `tw_session` Cookie，同時鎖定 Broadcaster 與 User 專屬功能退回 Guest 層級 |
| GET | `/dashboard` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；`period=7d|15d|30d` |
| GET | `/messages` | 三層共用（Guest 唯讀且無書籤；已登入傳他人 `viewer_user_id` 回傳 `403`）；`keyword`、頻道、發言者、日期及分頁 |
| GET | `/messages/{event_id}/thread` | 三層共用（Guest 唯讀；已登入傳他人 `viewer_user_id` 回傳 `403`）；往上找根、往下展開整棵對話樹 |
| GET | `/events/initiators` | 需登入（`401`）且具實況主／Admin 讀取權限（`403`）；回傳指定頻道（`broadcaster_id`）非聊天事件的已知發起者清單（不含匿名事件） |
| GET | `/events` | **需登入（Guest 回傳 `401`）**；`role=viewer` 限本人發起事件（`user_id == me`），`role=broadcaster` 限已授權實況主自身頻道（`broadcaster_id == me`），越權回傳 `403` |
| GET／POST | `/collections` | 需登入（`401`），嚴格限定本人 `user_id == me`（跨使用者回傳 `403`）；個人收藏清單／新增或重新收藏 |
| DELETE | `/collections/{event_id}` | 需登入（`401`），嚴格限定本人 `user_id == me`（`403`）；軟移除 |
| GET／POST | `/keywords` | 需登入（`401`），嚴格限定本人 `user_id == me`（`403`）；個人關鍵字清單／新增追蹤 |
| PATCH／DELETE | `/keywords/{keyword_id}` | 需登入（`401`），嚴格限定本人 `user_id == me`（`403`）；暫停、啟用／真實 `DELETE` 刪除追蹤 |
| GET | `/streams` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；場次清單（可篩選 `tag_id`；直播場次由 Twitch EventSub `stream.online`／`channel.update`／`stream.offline` 自動建立、更新與結束，無手動 `POST`/`PATCH` 端點） |
| GET／POST | `/tags` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；頻道標籤清單／建立標籤 |
| PUT／DELETE | `/tags/{tag_id}` | Tier 3 Broadcaster 專屬（`401`/`403`，須為本人頻道標籤）；更新標籤（須帶 `expected_updated_at`）／刪除標籤 |
| POST | `/streams/{stream_id}/tags` | Tier 3 Broadcaster 專屬（`401`/`403`，限本人頻道）；指派同頻道標籤 |
| DELETE | `/streams/{stream_id}/tags/{tag_id}` | Tier 3 Broadcaster 專屬（`401`/`403`，限本人頻道）；移除指派 |
| GET | `/analytics/overview` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；四項指標、每日訊息、五類分佈、今昨日摘要、追隨變化 |
| GET | `/analytics/followers/changes` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；新增／流失名單與淨增數 |
| GET | `/analytics/stream-timeline/{stream_id}` | Tier 3 Broadcaster 專屬（`401`/`403`，驗證 `stream_id` 屬於本人頻道）；`bucket_minutes`（預設 5）與高光區間 |
| GET | `/analytics/tag-performance` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；標籤與遊戲分類成效 |
| GET | `/analytics/top-interactors` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；`period` 互動排行榜 |
| GET | `/analytics/behavior-insights` | Tier 3 Broadcaster 專屬（`401`/`403`，限 `broadcaster_id == me`）；熱搜與熱門對話 |
| POST | `/webhooks/eventsub` | EventSub 通知、驗證與去重 |
| POST | `/simulator/emit` | **僅限 `DATA_BACKEND=mock` 模式**（`database` 模式回傳 `404`）；模擬注入 EventSub 事件（chat／follow／sub／cheer／stream 等），供 Mock 模式抽屜與助教測試使用 |

相容別名 `/analytics/interactions` 與 `/analytics/streams/{stream_id}/timeline` 分別對應 `/analytics/behavior-insights` 與 `/analytics/stream-timeline/{stream_id}`，回應相同。

### 回應與錯誤慣例

- 成功查詢與更新、收藏操作、登出、Webhook：`200`。
- 建立關鍵字及標籤：`201`。
- OAuth 登入與回呼重導向：`302`。
- 找不到使用者、頻道、訊息、事件、場次或標籤：`404`；其他使用者的關鍵字亦回傳 `404`。
- 未登入存取受保護端點（`GET /api/events`、`/api/collections`、`/api/keywords`、`/api/dashboard`、`/api/streams`、`/api/tags`、`/api/analytics/*`、`POST /api/auth/broadcaster/revoke`、`POST /api/auth/revoke`、`POST /api/auth/eventsub/sync`）：`401`。
- 越權存取（傳入他人 `user_id`／`viewer_user_id`、非實況主存取實況主端點、實況主存取他頻道 `broadcaster_id` 或他人場次之 `stream-timeline/{stream_id}`、或 EventSub Webhook HMAC 簽章不符）：`403`。
- 重複的使用者／頻道／關鍵字組合、同頻道重複標籤名稱或標籤版本過期：`409`。
- 跨頻道標籤指派／移除、跨頻道訊息回覆、不合法 EventSub 內容：`400`。
- 缺少必填參數、錯誤列舉、無效日期、負分頁值：`422`。
- 錯誤回應使用 FastAPI 的 `detail` 欄位。沒有硬刪除歷史事件的 API。

回應結構補充：

- 使用者物件：`{user_id, user_login, user_name, profile_image_url, is_broadcaster, collection_status}`。
- 場次、標籤及收藏清單：`{total, items}`；單筆建立／更新直接回傳物件。
- 收藏寫入：`{user_id, event_id, status, collected_at}`。收藏清單項目含事件摘要、`message`、`collected_at`、`has_thread`、`is_collected`。
- 標籤：`{tag_id, broadcaster_id, tag_name, description, updated_at}`；指派或移除回傳更新後的場次物件。
- 場次：`stream_id`、頻道資訊、`title`、`stream_category`、`started_at`、`ended_at`、`vod_status`、`tags` 與四個互動統計欄位。
- 互動分析：`{broadcaster_id, trending_searches:[{keyword,count}], hot_threads:[{root_event_id,message,view_count}]}`。
- 時間軸：`{stream_id,bucket_minutes,buckets,highlights}`；每個區間含 `started_at`、`message_count`、`reply_count`、`cheer_bits`、`new_subs`、`new_follows`、`is_highlight`。
- 分析總覽：`{broadcaster_id,period,metrics,daily_messages,event_distribution,today,yesterday,follower_changes}`。指標與 Dashboard 一致；今昨日摘要為 `messages/events/bits/subscriptions/follows`。
- 追隨變化：`{broadcaster_id,period,new_followers,lost_followers,net_change}`。
- 標籤成效：`{broadcaster_id,tags,categories}`，每組提供場次數、每小時訊息數、回覆率、平均 Bits、平均新訂閱。
- 互動排行榜：`{broadcaster_id,period,items}`；每列含使用者、發言數、收到回覆數、Bits、贈訂與綜合分數。

## Mock 資料與行為

- 三位實況主：`u_shroud`、`u_pokimane`、`u_xqc`；五位觀眾：`u_viewer1`、`u_gamer99`、`u_chatfan`、`u_nightowl`、`u_subking`。
- `st_101`、`st_102` 屬於 Shroud；`st_103` 屬於 Pokimane。`tag_1`／`tag_2` 屬於 Shroud、`tag_3` 屬於 Pokimane、`tag_4` 屬於 xQc。
- `ev_msg_1 → ev_msg_2 → ev_msg_3 → ev_msg_4` 是四層對話，另有分支與獨立訊息；查詢任一節點都會回傳同一棵完整樹，父節點先於子節點。
- 時間以啟動／重設當下 UTC 為基準產生，使 7／15／30 天展示不會隨固定日期過期。`reset()` 清除修改、收藏狀態、行為紀錄及去重索引，重建固定 ID 的種子資料。
- 日期可傳 `YYYY-MM-DD` 或 ISO 8601 時間；僅日期的 `end_date` 包含整個 UTC 當日，無時區時間視為 UTC。訊息及事件依發生時間由新到舊；`total` 與統計在分頁前計算。預設 `limit=30`、`offset=0`，每頁最多 500 筆。
- `viewer` 事件查詢須有 `viewer_user_id`，只含該使用者發起的非訊息事件（可搭配 `broadcaster_id` 篩選頻道）；`broadcaster` 須有 `broadcaster_id`，預設可看到該頻道含匿名在內的所有非訊息事件，亦可用 `user_id` 篩選特定發起者於該頻道之事件與統計。匿名事件一律 `user_id:null`、`user_name:"Anonymous"`。
- 收藏採 `in_collection`／`removed` 軟狀態；重複 POST 不增加列數，會更新收藏時間；重複 DELETE 安全。收藏者與事件發起者是不同概念。
- 收藏的 `collected_at`／`occurred_at` 排序由新到舊，`broadcaster` 依頻道名稱遞增；支援 `event_type` 篩選。
- 關鍵字去除前後空白、比對時忽略大小寫；`null` 頻道代表全站。計數每次從訊息重新計算，回應依契約命名為 **`total_matches`／`today_matches`**，不是 `match_count`。暫停項目仍可檢視歷史及目前匹配；`DELETE /api/keywords/{keyword_id}` 於 PostgreSQL 執行真實 `DELETE`（因 `tracked_keyword.status` 約束僅允許 `active` | `paused`），刪除後不列出並可重新建立。
- 標籤更新以 `updated_at` 做樂觀鎖；全域可重入鎖讓 mock 的版本檢查、去重與寫入成為原子操作。此鎖只適用單一程序，展示請勿使用多 worker。
- Dashboard 與分析依 UTC 日曆日統計；變化百分比比較前一段等長期間，前期為零時有新事件顯示 100%，兩期皆零則顯示 0%。追隨者指標表示期間內新增追隨事件數，淨增另由追隨變化提供。
- 事件統計依目前篩選結果計算；`follow_days` 為距最早符合條件追隨事件的天數，`sub_months_est` 以符合條件的訂閱事件數估算，並非完整帳務或訂閱權益狀態。
- 每次非空白關鍵字查詢寫入搜尋紀錄；全站搜尋歸入有命中結果的頻道。每次成功查看對話記錄根節點及焦點節點；熱門對話以根節點彙總，熱搜／熱門對話各回傳前十名。
- 時間軸包含空區間；高光分數為「訊息數＋回覆數＋Bits／100＋新訂閱數×3＋新追隨數」，達峰值 80% 且非零標為高光。互動榜分數為「訊息數＋收到回覆數×2＋Bits 每滿 100 的點數＋贈訂數×5」。

## EventSub Webhook

Webhook 支援 9 類訂閱：

| EventSub 類型 | 版本 | 處理行為／儲存目標 |
|---|---|---|
| `channel.chat.message` | v1 | 寫入 `message` 事件 |
| `channel.follow` | v2 | 寫入 `follow` 事件 |
| `channel.subscribe` | v1 | 寫入 `sub` 事件 |
| `channel.subscription.end` | v1 | 寫入 `sub_end` 事件 |
| `channel.subscription.gift` | v1 | 寫入 `gifting_sub` 事件 |
| `channel.cheer` | v1 | 寫入 `cheer` 事件 |
| `stream.online` | v1 | 自動建立 `stream` 場次（若通知缺少標題或分類，會呼叫 Twitch Helix `/helix/channels` 補齊） |
| `stream.offline` | v1 | 自動結束該頻道進行中之 `stream` 場次（寫入 `ended_at`） |
| `channel.update` | v2 | 自動更新該頻道進行中 `stream` 場次的標題與分類 |

從 `Twitch-Eventsub-Subscription-Type` 或 `subscription.type` 判斷類型；依 `Twitch-Eventsub-Message-Type` 處理三種訊息類型：
- `webhook_callback_verification`：以 `text/plain` 直接回傳 `challenge`。
- `notification`：寫入對應 PostgreSQL 事件表，或依 `stream.online`／`stream.offline`／`channel.update` 自動建立、結束、更新 `stream` 場次紀錄。
- `revocation`：確認接收並記錄 Twitch 撤銷訂閱通知（例如權限遭使用者移除或回呼連續失敗）。

只要已設定 `TWITCH_WEBHOOK_SECRET`、Twitch OAuth 憑證（`TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET`）或 `PUBLIC_BASE_URL` 任一項，端點即會強制使用 `Twitch-Eventsub-Message-Id + Twitch-Eventsub-Message-Timestamp + raw_body` 驗證 **HMAC-SHA256** 簽章（`Twitch-Eventsub-Message-Signature`）與時間戳有效性（未手動指定 `TWITCH_WEBHOOK_SECRET` 時自動退回使用由 `AUTH_SECRET` 衍生之金鑰），缺少標頭或簽章不符一律回傳 `403`。

通知以 `Twitch-Eventsub-Message-Id` 優先，否則使用 body 的 `notification_id` 去重。兩者皆未提供時產生新識別碼，因此無法辨識重送。成功寫入才記錄去重鍵，無效事件不會消耗識別碼；重送及併行重送都回傳原本的結果。`WebhookResult` 包含選填的 `event_id`（互動事件通知）與 `stream_id`（場次生命週期通知）：

```json
{"status":"accepted","duplicate":true,"event_id":"ev_...","stream_id":null}
```

未知發言者會建立平台使用者；頻道必須已存在。聊天使用 Twitch 的 `message.text`、`message_id`、`chatter_user_id` 等欄位；回覆以 `reply.parent_message_id` 對應已儲存訊息，找不到父訊息回傳 `404`，不同頻道回傳 `400`。於公開 HTTPS 環境（如 Railway）透過 **Authorize Broadcaster**（`GET /api/auth/twitch/authorize-broadcaster` → callback）授權實況主權限時，後端會自動呼叫 Twitch Helix EventSub API 為該實況主建立上述 9 類 Webhook 訂閱，亦可透過 `POST /api/auth/eventsub/sync`（須已登入且 `is_broadcaster = TRUE`）手動重新同步；呼叫 `POST /api/auth/broadcaster/revoke` 時會盡力（best-effort）取消上述訂閱並將 `is_broadcaster` 設回 `FALSE`。

EventSub 測試與即時事件寫入驗證皆直接使用簽章之 `POST /api/webhooks/eventsub` 端點。

## 功能測試與資料庫整合

專案根目錄 `pytest.ini` 已設定 `pythonpath = . backend`，從工作樹根目錄執行（免設 `PYTHONPATH`）：

- **🍎 macOS / 🐧 Linux**：
  ```bash
  DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional -v
  ```

- **🪟 Windows（`PowerShell`）**：
  ```powershell
  $env:DATA_BACKEND="mock"
  .venv\Scripts\python -m pytest tests/functional -v
  Remove-Item Env:DATA_BACKEND
  ```

- **🪟 Windows（`CMD`）**：
  ```cmd
  set "DATA_BACKEND=mock" && .venv\Scripts\python -m pytest tests/functional -v & set "DATA_BACKEND="
  ```

功能測試涵蓋健康檢查／儀表板、Twitch OAuth 認證流程、訊息與遞迴對話、事件與收藏、關鍵字與場次、分析與 Webhook；亦測試日期邊界、匿名化、重送、資料隔離、錯誤狀態碼及併行衝突。

`conftest.py` 使用 `TestClient(app)`，**只有 `DATA_BACKEND=mock` 才呼叫 `reset()`**。測試主體不讀取 Repository 私有資料、SQL 或 MongoDB，新增資料均經 HTTP；採唯一測試名稱，避免與先前測試的關鍵字／標籤衝突。測試會產生永久事件，請只對專用測試資料庫執行；資料庫應預先載入上述 anchor 使用者、場次、標籤與對話樹。

PostgreSQL／MongoDB `Repository` 已完整實作相同契約，預設即以 `DATA_BACKEND=database`（或 `db`）執行，保留收藏軟狀態、唯一約束、同頻道複合外鍵／驗證、版本鎖、EventSub 原子去重與 MongoDB 行為紀錄。Seed 的歷史時間固定在 2026 年 10–11 月；日期範圍外的儀表板可能為零，可透過簽章之 `POST /api/webhooks/eventsub` 寫入即時資料。

`.venv/`、`.pytest_cache/` 與 `__pycache__/` 已由既有 `.gitignore` 排除，不納入提交。

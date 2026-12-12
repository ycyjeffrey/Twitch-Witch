# Twitch Witch 後端

## 架構與啟動

FastAPI／Pydantic v2 提供 [REST API](api-contract.md)，Repository 可切換 PostgreSQL＋MongoDB 或記憶體 Mock。安裝與啟動指令（PowerShell、macOS／Linux）統一見 [README](../README.md)；從專案根目錄以 `--app-dir backend` 載入 `app.main:app`，不必設定 `PYTHONPATH` 或啟用虛擬環境。

- `backend/app/main.py`：路由、CORS、健康檢查、錯誤回應與 SPA 託管。
- `config.py`／`db.py`：設定、PostgreSQL pool、Mongo client 與關閉連線。
- `deps.py`：Repository 注入、Cookie 驗證、本人／頻道／Admin 權限檢查。
- `schemas.py`：請求與回應型別；`routers/`：HTTP 端點。
- `repositories/base.py`：介面與領域錯誤；`db_repo.py`：SQL、Mongo aggregation、交易與鎖；`mock_repo.py`：展示資料與 `reset()`。
- `services/`：Twitch OAuth token 加密／換發、EventSub 訂閱、追隨者同步。

本機 API 為 `http://localhost:8000/api`；Swagger UI 在 `/docs`，規格在 `/openapi.json`。

### 設定

`config.py` 以 `load_dotenv(override=False)` 讀取專案根目錄 `.env`；**程序環境變數優先**。設定有快取，變更後重啟後端。預設 DB 連線對應根目錄 `docker-compose.yml`，不使用 OAuth 時不必建立 `.env`。

| 變數 | 預設／用途 |
|---|---|
| `DATA_BACKEND` | `database`（亦接受 `db`）；`mock` 使用重啟即重設的記憶體資料 |
| `ENABLE_DEV_LOGIN` | `false`；設為 `true` 可在 DB 模式以 `/auth/mock/login` 登入示範管理員 `u_shroud`。正式部署勿開啟 |
| `DATABASE_URL` | 本機 PostgreSQL `localhost:5433/twitch_witch`，帳密對應 Compose；未設定或空字串使用內建開發連線 |
| `MONGO_URL`／`MONGO_DB` | `mongodb://localhost:27017`／`twitch_witch`；空的 `MONGO_URL` 使用預設 |
| `TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET` | 預設空；兩者皆填寫才啟用 Twitch OAuth 與訂閱管理 |
| `PUBLIC_BASE_URL` | 預設空；公開服務網址，未填時由 `RAILWAY_PUBLIC_DOMAIN` 推導 |
| `TWITCH_REDIRECT_URI` | 可覆寫 OAuth callback；本機為 `http://localhost:8000/api/auth/twitch/callback`，公開部署使用公開網址的 `/api/auth/twitch/callback` |
| `FRONTEND_URL` | 可覆寫登入後導向網址；本機為 `http://localhost:5173`，公開單服務部署使用公開網址 |
| `TWITCH_LOGIN_SCOPES` | 空字串；一般登入不要求 EventSub 權限 |
| `TWITCH_BROADCASTER_SCOPES` | `user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read`；未填時先讀舊名 `TWITCH_OAUTH_SCOPES`，再用此預設 |
| `EVENTSUB_CALLBACK_URL` | 可覆寫通知網址；否則使用公開網址的 `/api/webhooks/eventsub`。訂閱管理要求 `https://` |
| `TWITCH_WEBHOOK_SECRET` | HMAC-SHA256 金鑰；未填時由 `AUTH_SECRET` 衍生 |
| `AUTH_SECRET` | 內建值僅供開發；正式環境必須改為高強度隨機值，簽署 `tw_session`／`tw_oauth_state` |
| `TOKEN_ENCRYPTION_KEY` | Fernet key（32-byte urlsafe base64）或高強度密語；未填時由 `AUTH_SECRET` 經 SHA-256 衍生，用於 DB access／refresh token 加密 |
| `CRON_SECRET` | 預設空；排程端點以 `X-Cron-Secret` 或 `Authorization: Bearer <secret>` 驗證，未設回傳 `503` |
| `ADMIN_TWITCH_LOGINS`／`ADMIN_USER_IDS` | 預設空；逗號分隔白名單，採聯集；login 不分大小寫 |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173`；加入明確設定的前端／公開來源。`*` 會停用 Cookie credentials |

僅維運者設定 OAuth App 與伺服器秘密，訪客不需建立 App。Twitch Developer Console 的 callback 必須與實際 `TWITCH_REDIRECT_URI` 完全相符。勿提交 `.env`、token 或實際帳密；變更加密金鑰前須考慮既有 token 無法解密，變更 `AUTH_SECRET` 亦會使既有 Cookie 失效。

### 單容器 SPA 靜態檔案託管與 Railway 部署

- `frontend/dist/index.html` 存在時，後端掛載 `/assets` 並在 API 路由之後提供 SPA fallback，檔案範圍限於 `frontend/dist`。不存在時僅提供後端。
- 未知 `/api/*` 仍回傳 JSON `404`；`/docs`、`/redoc`、`/openapi.json` 不受 fallback 影響。根目錄 Dockerfile 建置前端供單服務部署。
- 公開 HTTPS 部署可用 `PUBLIC_BASE_URL` 或 Railway 網域推導網址；反向代理與分離前端部署須確認 callback、Cookie 與 CORS origin 一致。跨來源請求需攜帶 credentials，勿用 `*`。
- DB 模式 `/api/health` 執行 PostgreSQL `SELECT 1` 與 MongoDB `ping`；失效時回報 `status:"degraded"`，資料請求回傳 `503`，不自動切換 Mock。Mock 的兩個 `true` 旗標只代表模擬儲存層可用。
- 自訂連接埠時覆寫 `DATABASE_URL`／`MONGO_URL`／`MONGO_DB`；空庫初始化與備份還原見 [資料庫文件](database-sql.md)。勿把測試用 `55432`／`57017` 誤當本機預設 `5433`／`27017`。
- 舊庫若缺少聊天 UUID 欄位，先備份再執行下列 DDL；舊資料無法還原原始聊天 UUID，API 的 `message_id` 退回 `event_id`。

```sql
ALTER TABLE message_event
ADD COLUMN IF NOT EXISTS twitch_chat_message_id VARCHAR(128) UNIQUE;
```

## API 摘要

端點、欄位與回應見 [API 契約](api-contract.md)。歷史事件保留，場次由 EventSub 更新。

### 登入與權限

- **Guest**：可讀公開訊息與對話樹，無收藏狀態；健康檢查、公開使用者目錄／搜尋亦不需登入。事件搜尋與個人／頻道功能需登入。
- **User**：`GET /api/auth/twitch/login` 以 `TWITCH_LOGIN_SCOPES` 登入；簽章 `HttpOnly` `tw_session` 保存登入身分與 `login_token`。事件 viewer 視角、收藏、關鍵字僅限本人；傳入他人 `user_id`／`viewer_user_id` 回傳 `403`。
- **Broadcaster**：先登入，再以 `GET /api/auth/twitch/authorize-broadcaster`（固定 `force_verify=true`）授權。Callback 設 `is_broadcaster=true`、保留登入 token、保存 `broadcaster_token`，有 refresh token 時將加密 token／scopes／到期時間寫入 `broadcaster_oauth_token`。之後一般登入保留實況主狀態。
- **Admin**：依白名單判定，可讀跨頻道 Dashboard、事件／發起者、場次、標籤與分析；寫入仍限本人頻道。另有頻道清單與追隨同步端點；非實況主 Admin 須指定 `broadcaster_id`。
- `POST /api/auth/broadcaster/revoke` 撤銷 broadcaster token（含 DB 備援）、刪除 DB token、盡力取消訂閱並降回 User；`POST /api/auth/revoke` 撤銷持有的登入／實況主 token 並清除 Cookie。兩者回傳 `twitch_connections_url`；`POST /api/auth/logout` 只清 Cookie，不撤銷 Twitch 授權。
- `/api/auth/me` 回報身分、Admin、Mock／dev-login 狀態與實況主缺少的 scopes。`/api/auth/mock/login` 只在 Mock 或 `ENABLE_DEV_LOGIN=true` 可用；`/api/simulator/emit` 則始終只限 Mock。

### 回應與錯誤慣例

一般成功為 `200`，建立關鍵字／標籤為 `201`，OAuth 導向為 `302`。錯誤使用 `detail`：`400` 領域輸入錯誤、`401` 未登入／cron 密鑰錯誤、`403` 越權／Webhook 簽章錯誤、`404` 資源不存在、`409` 重複／版本衝突、`422` 請求驗證錯誤、`503` 儲存層不可用。細節見契約。

### 追隨者同步

Twitch 沒有即時 unfollow EventSub。外部每日排程呼叫 `POST /api/cron/sync-followers`，或由 Admin 呼叫 `POST /api/admin/sync-followers`；可選 query `broadcaster_id`，省略則處理所有符合資格的 token。服務本身不啟動排程器。

- DB 模式僅選取 `status=active` 且含 `moderator:read:followers` 的 token；需要時換發。缺 scope／無有效 token 的頻道不會列入本次結果，請先檢查 Admin 清單或重新授權。
- Helix 每頁 100 筆，HTTP timeout 15 秒；`429` 最多重試 3 次，每次退避最多 5 秒。網路、格式、重複 cursor 或明顯不完整清單視為失敗，不以部分資料推算退追。
- 首次同步建立基線；之後比較 MongoDB 快照，將每日 `followed`／`unfollowed` 與 run 寫入 PostgreSQL，提交後切換 Mongo active generation。
- 每頻道 PostgreSQL advisory lock 防止同時同步；同日差異鍵避免重複寫入。單頻道失敗列於 `results[].error`，不阻止其他頻道；請檢查 `failed`，不能只看 HTTP `200`。
- Token／抓取失敗記錄 failed run，保留有效快照；PG 提交後若 Mongo 切換失敗，檢查結果並重試。

## Mock 資料與行為

- 實況主：`u_shroud`、`u_pokimane`、`u_xqc`；觀眾：`u_viewer1`、`u_gamer99`、`u_chatfan`、`u_nightowl`、`u_subking`。
- Shroud 場次 `st_101`／`st_102`、標籤 `tag_1`／`tag_2`；Pokimane 場次 `st_103`、標籤 `tag_3`；xQc 標籤 `tag_4`。
- `ev_msg_1 → ev_msg_2 → ev_msg_3 → ev_msg_4` 為四層對話，另有分支；查任一節點均回傳整棵樹，父節點先於子節點。
- 時間以啟動／`reset()` 當下 UTC 產生；reset 清除修改、收藏、行為紀錄與去重索引，再建固定 ID。Mock 的鎖僅限單程序，勿用多 worker 展示。
- 收藏為 `in_collection`／`removed` 軟狀態；重複收藏更新時間，重複移除安全。關鍵字 trim、忽略大小寫，`null` 頻道表示全站；暫停仍顯示匹配，刪除後可重建（DB 為實體 DELETE）。
- 日期邊界、分頁、統計口徑、樂觀鎖與分析回應統一見契約；DB seed 時間固定於 2026 年 10–11 月，與 Mock 的相對日期不同，當期分析可能為零。

## EventSub Webhook

授權後嘗試建立下列訂閱，亦可呼叫 `POST /api/auth/eventsub/sync` 補建。需要 OAuth App 憑證、對應 scopes 與公開 HTTPS callback；本機 HTTP 回報 `skipped_non_https`。訂閱結果列於 `subscribed`／`already_subscribed`／`errors`。

| 類型 | 版本 | 處理 |
|---|---|---|
| `channel.chat.message` | 1 | `message` |
| `channel.follow` | 2 | `follow` |
| `channel.subscribe` | 1 | `sub` |
| `channel.subscription.end` | 1 | `sub_end` |
| `channel.subscription.gift` | 1 | `gifting_sub` |
| `channel.cheer` | 1 | `cheer` |
| `stream.online` | 1 | 建立場次，缺標題／分類時嘗試 Helix `/helix/channels` 補齊 |
| `stream.offline` | 1 | 結束進行中場次，寫入 `ended_at` |
| `channel.update` | 2 | 更新進行中場次的標題／分類 |

`POST /api/webhooks/eventsub` 依 header `Twitch-Eventsub-Subscription-Type` 或 body `subscription.type` 判斷訂閱類型：

- `webhook_callback_verification`：`200 text/plain` 回傳 `challenge`。
- `notification`（或省略 message type）：寫入互動事件或更新場次，回傳 `{status:"accepted",duplicate,event_id,stream_id}`，兩個 ID 可為 `null`。
- `revocation`：`200 {"status":"revoked"}` 確認接收；此路由本身不更新 DB token 狀態。

設定 `TWITCH_WEBHOOK_SECRET`、完整 OAuth 憑證或 `PUBLIC_BASE_URL` 任一條件成立時強制驗簽；請求只要帶 signature 亦會驗簽。需有 Message-Id、Message-Timestamp、Message-Signature 標頭，以 `sha256=`＋HMAC-SHA256(`message_id + timestamp + raw_body`) 比對，缺漏／不符回傳 `403`。**目前只把 timestamp 納入簽章，沒有檢查時間戳年齡。**

通知優先以 header Message-Id、其次 body `notification_id` 去重；皆無則產生新 ID，無法辨識重送。成功寫入才保存去重鍵，無效事件不消耗 ID；重送與併行重送回傳原結果。

頻道必須已存在，未知發言者會建立使用者。聊天保存 `message.text`、原始 `message_id`；`reply.parent_message_id` 必須對應已儲存的同頻道訊息（找不到 `404`、跨頻道 `400`）。即時寫入驗證請用簽章 Webhook；Mock Simulator 僅供離線展示。

## 功能測試與資料庫整合

測試見 [testing.md](testing.md)，初始化見 [database-sql.md](database-sql.md)，效能實測見 [performance-concurrency.md](performance-concurrency.md)。

`pytest.ini` 已設定 `. backend` 載入路徑。功能測試經 HTTP 操作；只有 Mock 會 reset，DB 測試可能永久寫入事件，務必使用專用測試庫並準備測試所需 seed，勿指向正式資料。

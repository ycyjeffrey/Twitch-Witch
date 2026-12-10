# Twitch Witch — 共用資料模型與 REST API 契約規格

本文件為 `feat/frontend`、`feat/backend`、`feat/database` 三個分支的單一事實來源（Single Source of Truth），確保各層獨立開發後合併串接時欄位名稱與型別完全一致。

---

## 1. 核心命名與列舉值規範

- **時間格式**：API 一律使用 ISO 8601 UTC 字串（例如 `"2026-11-05T06:30:00Z"`），前端統一以 **UTC+8（`Asia/Taipei`）**格式化顯示（見 `frontend/src/utils/time.js`）。
- **識別碼格式**：PostgreSQL Schema（`db/schema.sql`）中的 `event_id`、`stream_id`、`tag_id`、`keyword_id` 皆為字串型別（`VARCHAR(64)`），API 契約與範例一律以字串 ID 表示（如 `"ev_1001"`、`"tag_1"`、`"kw_1"`）。
- **事件類型（`event_type`）**：
  - `"cheer"`：Bits 小奇點打賞
  - `"follow"`：追隨頻道
  - `"sub"`：新訂閱（`tier` 為 `"1000"` | `"2000"` | `"3000"`）
  - `"sub_end"`：訂閱權益到期
  - `"gifting_sub"`：批次贈送訂閱
  - `"message"`：聊天室訊息（含一般訊息與回覆 `reply_to_event_id`）
  - *註：Twitch EventSub 不提供即時 `unfollow` 事件，每日追隨新增／退追差異由排程同步寫入 `follower_daily_change`，並透過 `GET /api/analytics/followers/changes` 提供查詢。*
- **嚴格每使用者／每實況主隔離之三層權限模型（3-Tier Guest / User / Broadcaster Model，沿用 `users.is_broadcaster` 零資料庫 Schema 變動）**：
  - **Tier 1 — 未登入訪客（Guest）**：**僅可唯讀存取 Message Search**（`GET /api/messages`、`GET /api/messages/{id}/thread`，不可書籤收藏）。`GET /api/events`、`Collections`、`Keyword Tracking` 與所有實況主端點皆須登入，未登入呼叫回傳 `401`。
  - **Tier 2 — 一般登入使用者（User，`is_broadcaster = FALSE`）**：透過 **Login with Twitch**（`GET /api/auth/twitch/login`，不請求 EventSub 權限）簽發簽章 `HttpOnly` `tw_session` Cookie（內含伺服器可驗證之 `login_token`，前端 JS 無法讀取），以 `viewer` 視角解鎖 **Message Search**、**Event Search**（嚴格限定本人發起事件 `user_id == me`）、**Collections**（本人 `user_id`）、**Keyword Tracking**（本人 `user_id`）及書籤收藏；側邊欄顯示 **Authorize Broadcaster** 按鈕。傳入他人 `user_id` 或 `viewer_user_id` 一律回傳 `403`。
  - **Tier 3 — 已授權實況主（Broadcaster，`is_broadcaster = TRUE`）**：點擊 **Authorize Broadcaster**（`GET /api/auth/twitch/authorize-broadcaster`，附帶 `force_verify=true`）授權 EventSub 權限後，於 `tw_session` Cookie 保存 `broadcaster_token`、將 `users.is_broadcaster` 設為 `TRUE`，解鎖 **Dashboard**、**Broadcaster Event Search**（僅本人頻道）、**Analytics**（含 `stream-timeline/{stream_id}` 頻道所有權驗證）與 **Stream Management / Tags**，所有實況主端點皆嚴格綁定本人 `broadcaster_id == me`（跨頻道存取回傳 `403`），並於 HTTPS 環境自動訂閱該頻道之 9 類 EventSub Webhook。後續重新登入保留 `is_broadcaster = TRUE` 無須重複授權。
  - **撤銷與登出**：呼叫 `POST /api/auth/broadcaster/revoke` 會透過 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷 `broadcaster_token`、刪除 EventSub Webhook 訂閱並將 `is_broadcaster` 設回 `FALSE`（保留基本登入退回 Tier 2 User，並回傳 `twitch_connections_url`）；呼叫 `POST /api/auth/revoke` 會撤銷所有持有的 Twitch OAuth Token（`broadcaster_token` 與 `login_token`）、取消 EventSub 訂閱、將 `is_broadcaster` 設為 `FALSE` 並清除 `tw_session` Cookie（退回 Tier 1 Guest，並回傳 `twitch_connections_url`）；呼叫 `POST /api/auth/logout` 則清除 `tw_session` Cookie 退回 Tier 1 Guest。
  - `viewer` 視角（User／Broadcaster 切換至個人視角）：使用本人 `viewer_user_id == me` 進行跨頻道／指定頻道訊息查詢（`Message Search`）、本人發起事件查詢與統計（`Event Search`）、個人收藏管理（`Collections`）與關鍵字追蹤（`Keyword Tracking`）。
  - `broadcaster` 視角（Tier 3 Broadcaster 專屬）：嚴格限定本人 `broadcaster_id == me` 查看頻道儀表板（`Dashboard`）、本頻道訊息與對話樹查詢（`Message Search`）、本頻道事件與發起者查詢（`Event Search`）、頻道互動深度分析（`Analytics`）以及場次與自訂 Tag 管理（`Stream Management`）。前端不提供任何「Active Channel」或「Viewing As」身分冒用下拉選單。
- **依據助教回饋修正**：
  - 移除實況主手動硬刪除歷史事件之 API。
  - `tag` 與 `stream_tag` 拆分為獨立表與複合外鍵，確保同頻道標籤唯一且不跨頻道混用。
  - `message_event.reply_to_event_id` 直接參照 `message_event(event_id)`。
  - 新增 `tracked_keyword` 資料表支援關鍵字追蹤功能。

---

## 2. REST API 端點規格（Base URL: `http://localhost:8000/api`）

### 2.1 健康檢查、Twitch OAuth 2.0 認證與身份清單
- **`GET /api/health`**
  - 回傳：`{ "status": "ok", "mode": "mock" | "database", "postgres": true, "mongodb": true }`
  - DB 模式分別 ping 真實資料庫；任一不可用時 `status: "degraded"`，對應旗標為 `false`。`DATA_BACKEND` 預設 `database`，亦接受 `db`；離線展示須明確設為 `mock`。
- **`GET /api/auth/me`**
  - 檢查 `tw_session` HttpOnly Cookie，回傳目前登入狀態與伺服器是否已設定 Twitch OAuth 憑證；`is_admin` 依環境變數 `ADMIN_TWITCH_LOGINS`／`ADMIN_USER_IDS` 於伺服器端計算（於 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 模式下 `u_shroud` 預設為管理員）；`mock_mode` 反映伺服器是否處於 `DATA_BACKEND=mock` 模式；`dev_login_enabled`（`bool`）於 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 時為 `true`（其餘為 `false`）；若為已授權實況主（`is_broadcaster = true`），額外回傳 `missing_broadcaster_scopes`（將 `broadcaster_oauth_token.granted_scopes` 與目前 `TWITCH_BROADCASTER_SCOPES` 比對後之缺少清單；無有效 token 時回傳完整所需清單）：
    ```json
    {
      "authenticated": true,
      "user": {
        "user_id": "12345678",
        "user_login": "streamer_abc",
        "user_name": "Streamer_ABC",
        "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/...",
        "is_broadcaster": true,
        "collection_status": "active"
      },
      "twitch_configured": true,
      "missing_broadcaster_scopes": [],
      "is_admin": false,
      "mock_mode": false,
      "dev_login_enabled": false
    }
    ```
- **`POST /api/auth/mock/login`**（於 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 時啟用；其餘情況回傳 `404`）
  - 僅於 `DATA_BACKEND=mock` 或明確設定 `ENABLE_DEV_LOGIN=true` 時可用（正式環境預設 `ENABLE_DEV_LOGIN=false` 回傳 `404`；而 `POST /api/simulator/emit` 仍嚴格限定 `DATA_BACKEND=mock` 模式）。簽發 `u_shroud` 之 `tw_session` HttpOnly Cookie 並回傳 `AuthStatus`（`authenticated: true`、`is_admin: true`、`user.is_broadcaster: true`、`dev_login_enabled: true`、`missing_broadcaster_scopes: []`），供 TA 與本機展示無須 Twitch OAuth 一鍵登入管理員暨實況主視角。
- **`GET /api/admin/broadcasters`**（Admin 專屬）
  - 需已登入且符合環境變數 `ADMIN_TWITCH_LOGINS` 或 `ADMIN_USER_IDS` 白名單（未登入回傳 `401`，非管理員回傳 `403`）。
  - 回傳所有已授權實況主（`users.is_broadcaster = TRUE`）之清單，包含 OAuth Token 健康狀態（`token_status`: `"active" | "missing" | "refresh_failed" | "revoked"`、`missing_scopes`、`token_expires_at`、`token_updated_at`）與活動統計（`total_events` 僅計算非聊天事件 `event_type <> 'message'`、`total_messages` 獨立計算聊天訊息 `event_type = 'message'`、`total_streams`、`last_event_at`）。
  - **跨頻道唯讀檢視（Backend-Enforced Read-Only Inspection）**：Admin 呼叫實況主唯讀端點（`GET /api/dashboard`、`GET /api/events?role=broadcaster`、`GET /api/events/initiators`、`GET /api/users/search?scope=initiator`、`GET /api/analytics/*` 含 `stream-timeline/{stream_id}`、`GET /api/streams`、`GET /api/tags`）時，可傳入任意實況主之 `broadcaster_id` 檢視該頻道資料；所有寫入端點（Tag CRUD、Stream Tag 綁定、`POST /api/auth/eventsub/sync`、`POST /api/auth/broadcaster/revoke`）仍嚴格限制 `broadcaster_id == self`，確保跨頻道檢視於後端強制唯讀。
- **`POST /api/admin/sync-followers?broadcaster_id={optional}`**（Admin 專屬）
  - 需已登入且具 Admin 權限（未登入回傳 `401`，非管理員回傳 `403`）。
  - 手動觸發每日追隨者同步作業（若提供 `broadcaster_id` 則僅同步單一實況主，否則同步所有具備 `moderator:read:followers` 且 Token 為 `active` 之實況主），透過兩階段同步比對 MongoDB 版本化快照桶並將每日新增／退追差異寫入 PostgreSQL `follower_daily_change` 與 `follower_sync_run`。
  - 回傳 `FollowerSyncResponse`：`{ "sync_date": "2026-11-05", "total_broadcasters": 2, "succeeded": 2, "failed": 0, "results": [ { "broadcaster_id": "...", "status": "completed" | "failed", "is_baseline": false, "follower_count": 120, "gained_count": 3, "lost_count": 1, "error": null } ] }`。
- **`POST /api/cron/sync-followers?broadcaster_id={optional}`**（外部排程 Cron 專屬）
  - 以環境變數 `CRON_SECRET` 進行常數時間驗證（支援 `X-Cron-Secret: <secret>` 或 `Authorization: Bearer <secret>` 標頭）。未設定 `CRON_SECRET` 時回傳 `503`；缺少或錯誤密鑰回傳 `401`。
  - 執行邏輯與回應格式（`FollowerSyncResponse`）與 `POST /api/admin/sync-followers` 相同。
- **`GET /api/auth/twitch/login`**（Tier 2 基本登入）
  - 產生簽章防偽 `state`（`intent = "login"`）並寫入 `tw_oauth_state` HttpOnly Cookie，回傳 `302` 重導向至 `https://id.twitch.tv/oauth2/authorize`。預設使用 `TWITCH_LOGIN_SCOPES`（預設為空字串 `""`，**不請求任何 EventSub 權限**）。若尚未設定 `TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET`，則重導向至 `${FRONTEND_URL}/?auth_error=twitch_not_configured`。
  - **站台維運者 vs. 造訪使用者／實況主模型**：僅由站台維運者註冊一個 Twitch OAuth App，任何造訪本站的使用者與實況主皆無須設定環境變數即可直接登入與授權。
- **`GET /api/auth/twitch/authorize-broadcaster`**（Tier 3 實況主授權）
  - 需先登入（有效 `tw_session` Cookie）；未登入時重導向至 `${FRONTEND_URL}/?auth_error=login_required`。
  - 產生簽章防偽 `state`（`intent = "broadcaster_authorize"`）並寫入 `tw_oauth_state` HttpOnly Cookie，回傳 `302` 重導向至 `https://id.twitch.tv/oauth2/authorize`，固定帶入 `force_verify=true`（確保重新授權時 Twitch 必然提示同意畫面）並請求 `TWITCH_BROADCASTER_SCOPES`（預設 `user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read`，未設定時退回 `TWITCH_OAUTH_SCOPES`）。
- **`GET /api/auth/twitch/callback`**
  - 驗證 `state`、向 Twitch 交換 Access Token、透過 Helix `/users` 取得使用者資料並簽發簽章 `HttpOnly` `tw_session` Cookie（於伺服器可驗證之 payload 中保存 `login_token`／`broadcaster_token`，不暴露給前端 JS）：
    - 若 `intent == "login"`：upsert 至 `users` 時**保留既有 `is_broadcaster` 狀態**（新使用者預設為 `FALSE`，已授權實況主再次登入仍維持 `TRUE` 無須重複授權），保存 `login_token`，並重導向至 `${FRONTEND_URL}/?auth=success`。
    - 若 `intent == "broadcaster_authorize"`：upsert 至 `users` 並設定 `is_broadcaster = TRUE`，保存 `broadcaster_token`（同時保留既有 `login_token`）；若 `EVENTSUB_CALLBACK_URL`（或公開網址推導）為有效公開 `https://` 網址，會自動為該實況主頻道註冊 9 類 EventSub Webhook 訂閱，並重導向至 `${FRONTEND_URL}/?auth=broadcaster_authorized&eventsub=<status>`。
  - 失敗時清除 `tw_oauth_state` 並重導向至 `${FRONTEND_URL}/?auth_error=...`。
- **`POST /api/auth/broadcaster/revoke`**
  - 需已登入（未登入回傳 `401`）。透過 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷 `tw_session` 中的 `broadcaster_token`、盡力（best-effort）刪除該頻道之 EventSub Webhook 訂閱，並將 `users.is_broadcaster` 設為 `FALSE`；保留基本登入狀態（`login_token` 與有效 `tw_session` Cookie），回傳更新後的 `AuthStatus`（`authenticated: true`、`user.is_broadcaster: false`、`twitch_connections_url: "https://www.twitch.tv/settings/connections"`），前端隨即鎖定實況主頁面退回 Tier 2 User 層級。
- **`POST /api/auth/revoke`**
  - 需已登入（未登入回傳 `401`）。透過 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷目前持有的**所有** Twitch OAuth Token（`broadcaster_token` 與 `login_token`）；若使用者具實況主身分則一併取消 EventSub Webhook 訂閱並將 `users.is_broadcaster` 設為 `FALSE`；清除 `tw_session` Cookie（登出退回 Tier 1 Guest），並回傳 `{ "authenticated": false, "user": null, "twitch_configured": true | false, "twitch_connections_url": "https://www.twitch.tv/settings/connections" }`。
- **`POST /api/auth/eventsub/sync`**
  - 同時要求**已登入（未登入回傳 `401`）**與**已授權實況主（`is_broadcaster = TRUE`，否則回傳 `403`）**。主動為目前登入之實況主頻道檢查並補建 9 類 Twitch EventSub Webhook 訂閱（`channel.chat.message`、`channel.follow`、`channel.subscribe`、`channel.subscription.end`、`channel.subscription.gift`、`channel.cheer`、`stream.online` v1、`stream.offline` v1、`channel.update` v2），回傳同步結果摘要；若非公開 HTTPS `EVENTSUB_CALLBACK_URL` 或未設定 Twitch 憑證則回傳對應狀態。
- **`POST /api/auth/logout`**
  - 清除 `tw_session` Cookie，鎖定 Broadcaster 與 User 專屬功能並退回 Guest 層級，回傳 `{ "authenticated": false, "user": null, "twitch_configured": true | false }`。
- **`GET /api/users`**
  - 取得平台使用者與實況主基本目錄清單（**不可用於前端身分冒用或切換操作帳號**；前端篩選器改用下方 `GET /api/users/search` 按輸入即時查詢，避免直接展開完整名單）。
  - 回傳：
    ```json
    {
      "users": [
        {
          "user_id": "u_streamer_abc",
          "user_login": "streamer_abc",
          "user_name": "Streamer_ABC",
          "profile_image_url": null,
          "is_broadcaster": true,
          "collection_status": "active"
        }
      ]
    }
    ```
- **`GET /api/users/search?q=<text>&scope=broadcaster|chatter|initiator&broadcaster_id=<id>&limit=8`**
  - 供前端 `UserLookupInput` 自動完成輸入框以 Twitch `login` 或 `display_name` 模糊搜尋（前綴相符優先，預設回傳最多 `8` 筆、上限 `20` 筆，空白時不回傳清單）：
    - `scope=broadcaster`：公開查詢已授權實況主（`is_broadcaster = TRUE`）。
    - `scope=chatter`：查詢曾發送聊天訊息（`event_type = 'message'`）之使用者；若提供 `broadcaster_id` 則限定該頻道。
    - `scope=initiator`：嚴格要求登入且為已授權實況主本人（`401`／`403`），限定查詢本人頻道非聊天事件（`event_type <> 'message'`）之發起者。

### 2.2 Dashboard（總覽儀表板 — Tier 3 Broadcaster 專屬，Admin 可跨頻道唯讀檢視）
- **`GET /api/dashboard?broadcaster_id={id}&period=7d|15d|30d`**
  - **權限**：需已登入（`401`）且 `is_broadcaster = TRUE`（或 `is_admin = TRUE`），一般實況主之 `broadcaster_id` 須等於本人 `user_id`（否則回傳 `403`）。
  - **統計口徑**：`metrics.total_events`、`event_activity` 與 `recent_events` 皆**排除聊天訊息**（`event_type <> 'message'`，與 `Event Search` 語意一致）；聊天訊息另行獨立統計於 `metrics.messages`。另回傳 `event_activity_by_type`（涵蓋 `follow`、`sub`、`sub_end`、`gifting_sub`、`cheer`、`message` 六類事件之每日序列），供前端 Dashboard 依使用者選擇的單一事件類型繪製趨勢圖。
  - 回傳：
    ```json
    {
      "broadcaster_id": "u_streamer_abc",
      "period": "7d",
      "metrics": {
        "total_events": { "value": 12480, "change_pct": 12.5 },
        "messages": { "value": 8521, "change_pct": 8.2 },
        "followers": { "value": 2340, "change_pct": 5.1 },
        "total_subscriptions": { "value": 486, "change_pct": 3.4 }
      },
      "event_activity": [
        { "date": "2026-11-01", "label": "Mon", "count": 1420 }
      ],
      "recent_events": [
        {
          "event_id": "ev_1001",
          "event_type": "follow",
          "user_id": "u_viewer_01",
          "user_name": "viewer_01",
          "broadcaster_id": "u_streamer_abc",
          "broadcaster_name": "streamer_abc",
          "summary": "Started following the channel",
          "occurred_at": "2026-11-05T14:30:00Z"
        }
      ]
    }
    ```

### 2.3 Message Search & Recursive Thread（訊息搜尋與對話樹 — 三層共用，Guest 唯讀）
- **`GET /api/messages`**
  - **權限**：未登入訪客（Guest）可唯讀查詢公開訊息（忽略 `viewer_user_id`，回傳 `is_collected: false`）；已登入使用者若傳入他人 `viewer_user_id` 回傳 `403`。
  - Query 參數：`keyword`、`broadcaster_id`、`chatter_id`、`start_date`、`end_date`、`viewer_user_id`、`limit`（預設 30）、`offset`（預設 0）
  - 副作用：非空白關鍵字查詢於 MongoDB `search_logs` 寫入一筆搜尋行為紀錄；全站搜尋保存未分頁結果的命中頻道。
  - `message_id` 為 `message_event.twitch_chat_message_id`，舊資料無原始 UUID 時退回 `event_id`；可用於 EventSub `reply.parent_message_id`。
  - 回傳：
    ```json
    {
      "total": 128,
      "items": [
        {
          "event_id": "ev_msg_502",
          "message_id": "550e8400-e29b-41d4-a716-446655440001",
          "user_id": "u_viewer_01",
          "user_name": "viewer_01",
          "color": "#A970FF",
          "broadcaster_id": "u_streamer_abc",
          "broadcaster_name": "streamer_abc",
          "message": "That was an amazing play!",
          "reply_to_event_id": "ev_msg_501",
          "has_thread": true,
          "is_collected": false,
          "occurred_at": "2026-11-05T14:32:00Z"
        }
      ]
    }
    ```
- **`GET /api/messages/{event_id}/thread?viewer_user_id={uid}`**
  - **權限**：未登入訪客（Guest）可唯讀展開對話樹（`is_collected: false`）；已登入使用者若傳入他人 `viewer_user_id` 回傳 `403`。
  - 使用 PostgreSQL `WITH RECURSIVE` 向上追溯對話根節點並向下展開所有回覆樹。
  - 副作用：於 MongoDB `thread_view_logs` 寫入 root／focal 點閱紀錄；DB 節點依 `depth, occurred_at, event_id` 排序，根節點優先。
  - 回傳：
    ```json
    {
      "root_event_id": "ev_msg_501",
      "focal_event_id": "ev_msg_502",
      "nodes": [
        {
          "event_id": "ev_msg_501",
          "reply_to_event_id": null,
          "depth": 0,
          "user_id": "u_streamer_abc",
          "user_name": "streamer_abc",
          "broadcaster_id": "u_streamer_abc",
          "broadcaster_name": "streamer_abc",
          "message": "Did you see that play?",
          "is_collected": true,
          "occurred_at": "2026-11-05T14:30:00Z"
        }
      ]
    }
    ```

### 2.4 Event Search（事件查詢與參與度／貢獻統計 — 需登入）
- **`GET /api/events/initiators?broadcaster_id=<id>`**
  - **權限**：須為已授權實況主，且 `broadcaster_id` 必須是本人頻道（Guest／一般使用者或跨頻道查詢回傳 `401`／`403`）。
  - 回傳 `UsersResponse`，僅包含在本人頻道至少發起一筆可供 Event Search 查詢的非聊天事件（`event_type <> 'message'`）之使用者；匿名事件不會產生選項。若無符合事件則 `users` 為空。本人若曾在頻道發起此類事件亦會列入。
- **`GET /api/events`**
  - **權限**：**需要登入（Guest 呼叫回傳 `401`）**。
    - `role=viewer`：嚴格限定查詢本人發起之事件（`user_id == me`）；若傳入他人 `viewer_user_id` 或 `user_id` 回傳 `403`。
    - `role=broadcaster`：須具備 `is_broadcaster = TRUE` 且 `broadcaster_id == me`（未授權實況主或查詢他頻道皆回傳 `403`）。
  - Query 參數：`role`（`viewer` | `broadcaster`）、`viewer_user_id`、`broadcaster_id`、`user_id`（`role=broadcaster` 時可選填事件發起者 ID，用於篩選特定觀眾於該頻道發起之事件與累積貢獻）、`event_type`（可選：`follow`, `sub`, `gifting_sub`, `cheer`, `sub_end`）、`query`（發起者名稱或附帶文字）、`start_date`、`end_date`、`limit`、`offset`
  - 回傳：
    ```json
    {
      "total": 84,
      "items": [
        {
          "event_id": "ev_cheer_601",
          "event_type": "cheer",
          "user_id": "u_viewer_03",
          "user_name": "viewer_03",
          "is_anonymous": false,
          "broadcaster_id": "u_streamer_abc",
          "broadcaster_name": "streamer_abc",
          "summary": "Cheered 100 Bits: PogChamp clutch!",
          "bits": 100,
          "tier": null,
          "gift_total": null,
          "is_collected": false,
          "occurred_at": "2026-11-05T14:35:00Z"
        }
      ],
      "statistics": {
        "follow_days": 185,
        "sub_months_est": 6,
        "total_subscriptions": 12,
        "total_bits": 77777,
        "total_gifted_subs": 48
      }
    }
    ```

### 2.5 Collections（事件與訊息收藏 — 需登入，僅限本人）
- **權限**：所有收藏端點皆需登入（未登入回傳 `401`），且嚴格綁定本人 `user_id == me`（傳入他人 `user_id` 回傳 `403`）。
- **`GET /api/collections?user_id={uid}&event_type={all|message|follow|sub|cheer|gifting_sub}&sort={collected_at|occurred_at|broadcaster}`**
  - 回傳：`{ "total": 3, "items": [ ...含 event 摘要、collected_at、has_thread... ] }`
- **`POST /api/collections`**
  - Body：`{ "user_id": "u_viewer_01", "event_id": "ev_msg_501" }`
  - 具備交易與 Row Lock 保護（重複收藏或取消後重收藏會安全更新 `status = 'in_collection'` 與 `collected_at`）。
- **`DELETE /api/collections/{event_id}?user_id={uid}`**
  - 將 `collects.status` 更新為 `'removed'`（軟移除，保留歷史狀態）。

### 2.6 Keyword Tracking（關鍵字追蹤 — 需登入，僅限本人）
- **權限**：所有關鍵字端點皆需登入（未登入回傳 `401`），且嚴格綁定本人 `user_id == me`（傳入他人 `user_id` 回傳 `403`）。
- **`GET /api/keywords?user_id={uid}`**
  - 每個項目另含 `created_at`（真實建立時間，UTC）；全域 `broadcaster_id`／`broadcaster_name` 為 `null`，由前端顯示 All Broadcasters。
  - 回傳：
    ```json
    {
      "summary": {
        "tracked_keywords": 4,
        "total_matches": 2456,
        "matches_today": 184
      },
      "items": [
        {
          "keyword_id": "kw_1",
          "user_id": "u_viewer_01",
          "keyword": "GG",
          "broadcaster_id": "u_streamer_abc",
          "broadcaster_name": "streamer_abc",
          "status": "active",
          "created_at": "2026-11-01T10:00:00Z",
          "total_matches": 856,
          "today_matches": 64,
          "latest_matches": [
            { "event_id": "ev_msg_510", "user_name": "viewer_03", "message": "GG everyone!", "occurred_at": "2026-11-05T14:35:00Z" }
          ]
        }
      ]
    }
    ```
- **`POST /api/keywords`** — Body：`{ "user_id": "...", "keyword": "...", "broadcaster_id": "..." | null }`
- **`PATCH /api/keywords/{keyword_id}`** — Body：`{ "user_id": "...", "status": "active" | "paused" }`
- **`DELETE /api/keywords/{keyword_id}?user_id={uid}`** — 於 PostgreSQL 執行真實 `DELETE` 移除該筆追蹤紀錄（因 `tracked_keyword.status` 約束僅允許 `'active'` | `'paused'`，非軟刪除；回應物件會回傳 `status: "deleted"` 作為刪除確認）。

### 2.7 Stream Management（直播場次與自訂 Tag 管理 — Tier 3 Broadcaster 專屬）
- **權限**：所有場次與 Tag 端點皆需登入（`401`）且 `is_broadcaster = TRUE`，並嚴格驗證 `broadcaster_id == me` 與資源所有權（非實況主或操作他頻道資源皆回傳 `403`）。
- **場次生命週期說明**：直播場次（`stream`）完全由 Twitch EventSub Webhook（`stream.online`、`channel.update`、`stream.offline`）自動建立、更新與結束，不提供手動建立或修改場次的 REST 端點（已移除 `POST /api/streams` 與 `PATCH /api/streams/{stream_id}`）；REST 端點保留場次查詢與自訂標籤管理。
- **`GET /api/streams?broadcaster_id={id}&tag_id={optional}`**
  - 回傳場次列表（含標題、分類、起迄時間、`vod_status`、已套用的 `tags` 陣列，以及該場次的即時互動摘要 `message_count`, `cheer_bits`, `new_follows`, `new_subs`）。
- **`GET /api/tags?broadcaster_id={id}`** — 取得該頻道所有自訂標籤。
- **`POST /api/tags`** — Body：`{ "broadcaster_id": "...", "tag_name": "聯動", "description": "與其他實況主合作直播" }`
- **`PUT /api/tags/{tag_id}`** — Body：`{ "broadcaster_id": "...", "tag_name": "...", "description": "...", "expected_updated_at": "..." }`（支援樂觀鎖／Row Lock 併行控制驗證）。
- **`DELETE /api/tags/{tag_id}?broadcaster_id={optional}`** — 刪除指定自訂標籤及其場次關聯。
- **`POST /api/streams/{stream_id}/tags`** — Body：`{ "broadcaster_id": "...", "tag_id": "tag_1" }`
- **`DELETE /api/streams/{stream_id}/tags/{tag_id}?broadcaster_id={id}`**

### 2.8 Analytics & Channel Interaction Extensions（頻道互動分析 — Tier 3 Broadcaster 專屬）
- **權限**：所有分析端點皆需登入（`401`）且 `is_broadcaster = TRUE`，並嚴格驗證 `broadcaster_id == me`（含 `GET /api/analytics/stream-timeline/{stream_id}` 驗證該場次屬於本人頻道；跨頻道存取一律回傳 `403`）。
- **`GET /api/analytics/overview?broadcaster_id={id}&period=7d|15d|30d`**
  - 回傳 Figma `Analytics` 頁面所需的 4 大指標、每日訊息折線圖、5 類事件分佈長條圖、今昨日摘要，以及 `follower_changes`（新增／流失／淨增追隨者名單）。
  - 指標僅代表選定 UTC 期間內已收錄事件，不是目前追隨／訂閱會員總數或金額。新增 `metrics.total_bits`、`metrics.avg_messages_per_day`、`daily_follows`、`daily_bits`、`subscription_distribution` 與 `gift_stats`。
  - `gift_stats.total_gifted` 按贈訂份數加總，`avg_gift_batch` 為每筆贈訂事件平均份數；層級依真實紀錄統計。缺少數量或無可辨識贈送者時對應欄位為 `null`，不補示範值。
- **`GET /api/analytics/followers/changes?broadcaster_id={id}&period=7d|15d|30d`**
  - 單獨查詢選定期間之追隨者變化明細，直接讀取 PostgreSQL `follower_daily_change`（由每日追隨者同步排程寫入之 `followed` / `unfollowed` 差異紀錄），回傳 `{ broadcaster_id, period, new_followers, lost_followers, net_change }`。
- **`GET /api/analytics/stream-timeline/{stream_id}?bucket_minutes=5`**（延伸互動分析 1：單場直播高光時間軸）
  - 回傳每 N 分鐘的聊天訊息數、回覆訊息數、Bits 數與訂閱／追隨峰值，自動標註互動高光時刻（Highlight Buckets）。
- **`GET /api/analytics/tag-performance?broadcaster_id={id}`**（延伸互動分析 2：自訂 Tag 與遊戲分類成效比較）
  - 比較各 `tag`（如「工商」「聯動」「歌回」）與 `stream_category` 的場次數、每小時訊息熱度、對話回覆率、場均 Bits 與場均新訂閱。
- **`GET /api/analytics/top-interactors?broadcaster_id={id}&period=30d`**（延伸互動分析 3：核心互動觀眾榜）
  - 統計發言數、引發回覆數（被 Reply 次數）、Bits 打賞、贈訂數與綜合互動分數排行。
- **`GET /api/analytics/behavior-insights?broadcaster_id={id}`**（延伸互動分析 4：MongoDB 觀眾行為分析）
  - 透過 MongoDB Aggregation 統計熱搜關鍵字排行與最常被點閱回顧的對話串（Hot Threads）。

### 2.9 EventSub Webhook 端點
- **`POST /api/webhooks/eventsub`** — 接收標準格式 Twitch EventSub Webhook 請求（支援 9 類訂閱：`channel.chat.message`、`channel.follow`、`channel.subscribe`、`channel.subscription.end`、`channel.subscription.gift`、`channel.cheer`、`stream.online` v1、`stream.offline` v1、`channel.update` v2）：
  - 只要已設定 `TWITCH_WEBHOOK_SECRET`、Twitch OAuth 憑證（`TWITCH_CLIENT_ID`／`TWITCH_CLIENT_SECRET`）或 `PUBLIC_BASE_URL`（例如 Railway 公開 HTTPS 網域）任一項，即強制執行 **HMAC-SHA256** 簽章驗證（`Twitch-Eventsub-Message-Signature` 與防重放時間戳驗證；未手動指定 `TWITCH_WEBHOOK_SECRET` 時自動退回使用由 `AUTH_SECRET` 衍生之密鑰），缺少標頭或簽章不符一律回傳 `403`。
  - 支援 `webhook_callback_verification`（以 `text/plain` 回傳 `challenge`）、`notification`（透過 `Twitch-Eventsub-Message-Id`／`notification_id` 冪等去重寫入），以及 `revocation`（回傳 `204`／`200` 確認接收並記錄撤銷狀態）。
  - 場次生命週期事件處理：`stream.online`（v1）會在開台通知缺少標題或分類時呼叫 Twitch Helix `/helix/channels` 補齊資訊並自動建立 `stream` 紀錄；`channel.update`（v2）自動更新進行中場次的標題與分類；`stream.offline`（v1）自動將進行中場次標記為已結束（寫入 `ended_at`）。
  - **`WebhookResult` 回應結構**：`{ "status": "accepted", "duplicate": false, "event_id": "ev_..." | null, "stream_id": "st_..." | null }`（`event_id` 與 `stream_id` 皆為選填欄位；互動事件通知回傳 `event_id`，直播場次生命週期通知回傳 `stream_id`）。
  - EventSub 事件測試與壓測請直接使用簽章之 `POST /api/webhooks/eventsub` 端點。
- **`POST /api/simulator/emit`**（Mock 模式專屬；`DATA_BACKEND != mock` 時回傳 `404`）
  - 僅於 `DATA_BACKEND=mock` 時可用，供前端側邊欄 Event Simulator 抽屜即時送出模擬 EventSub 事件並寫入 MockRepository，回傳標準 `WebhookResult`。
  - Request Body（`MockEmitRequest`）：
    - 必填：`broadcaster_id`、`subscription_type`（支援 8 類：`channel.chat.message`、`channel.follow`、`channel.subscribe`、`channel.subscription.end`、`channel.subscription.gift`、`channel.cheer`、`stream.online`、`stream.offline`）
    - 選填：`user_id`、`message`、`color`、`reply_to_event_id`、`tier`（`"1000" | "2000" | "3000"`）、`total`（1–100）、`bits`（1–1000000）、`is_gift`（預設 `false`）、`is_anonymous`（預設 `false`）、`title`、`game_name`、`notification_id`

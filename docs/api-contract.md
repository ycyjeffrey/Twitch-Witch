# Twitch Witch — 共用資料模型與 REST API 契約規格

本機 Base URL：`http://localhost:8000/api`。下列路徑省略 `/api`；即時型別與驗證規格見後端 `/docs`、`/openapi.json`，設定與同步流程見 [backend.md](backend.md)。

## 1. 核心命名與列舉值規範

- **時間**：回應使用 ISO 8601 UTC；前端以 `Asia/Taipei`（UTC+8）顯示。日期篩選接受 `YYYY-MM-DD` 或 ISO 8601；無時區時間視為 UTC，僅日期的 `end_date` 包含整個 UTC 當日。
- **ID**：DB 的 `event_id`／`stream_id`／`tag_id`／`keyword_id` 是 `VARCHAR(64)` 字串；請勿把示範 ID 當成數字。
- **事件**：`message`、`follow`、`sub`、`sub_end`、`gifting_sub`、`cheer`；`tier` 為 `1000|2000|3000`。事件搜尋排除 `message`。Twitch 沒有即時 unfollow 通知，退追由每日快照差異提供。
- **分頁**：僅訊息／事件搜尋使用 `limit=30`（1–500）、`offset=0`（≥0），發生時間由新到舊；`total` 與統計在分頁前計算。其他清單不接受這組分頁參數。
- **期間**：`period=7d|15d|30d`，預設 `7d`，僅互動榜預設 `30d`；依 UTC 日曆日。百分比比較前段等長期間，前期零而本期非零為 100%，兩期零為 0%。
- **輸入**：body 欄位未標「選填」即必填；一般型別請求拒絕額外欄位。Query 的本人 ID 可由 session 補入。

### 身分與共用回應

- 登入使用簽章 `HttpOnly` `tw_session` Cookie；跨來源呼叫須攜帶 credentials。Guest 可讀訊息／對話樹、健康檢查、公開使用者目錄與搜尋，不可收藏。
- User 的 viewer 事件、收藏、關鍵字僅限本人；可省略的 `user_id`／`viewer_user_id` 預設本人，明確傳他人為 `403`。Guest 訊息／對話查詢不帶 `viewer_user_id`，`is_collected=false`；帶入非空本人 ID 欄位仍回 `403`。
- Broadcaster 須 `is_broadcaster=true`，頻道功能限本人。Admin 可跨頻道唯讀 Dashboard、broadcaster 事件／發起者、場次、標籤及分析；寫入不獲豁免。未具實況主身分的 Admin 須明確指定待檢視 `broadcaster_id`（否則 `400`）。
- 除另述外，頻道 GET 的 `broadcaster_id` 選填，預設本人；非 Admin 傳他人為 `403`。時間軸依場次所有權驗證，不接受 `broadcaster_id`。
- `User = {user_id,user_login,user_name,profile_image_url:null|string,is_broadcaster,collection_status}`；`UsersResponse = {users:[User]}`。
- `AuthStatus = {authenticated,user:User|null,twitch_configured,is_admin,mock_mode,dev_login_enabled}`；選擇性附加 `missing_broadcaster_scopes:[string]`、`twitch_connections_url`，呼叫端不應假設所有端點皆回傳選填欄位。
- `EventSummary = {event_id,event_type,user_id:null|string,user_name,broadcaster_id,broadcaster_name,summary,occurred_at}`。
- `Metric = {value,change_pct}`；一般清單為 `{total,items:[...]}`，單筆建立／更新直接回傳物件。

## 2. REST API 端點規格（Base URL: `http://localhost:8000/api`）

### 2.1 健康檢查、Twitch OAuth 2.0 認證與身份清單

**健康與登入**

- `GET /health` → `{status:"ok"|"degraded",mode:"mock"|"database",postgres,mongodb}`。DB 旗標為連線檢查結果，Mock 為模擬狀態。
- `GET /auth/me` → `AuthStatus`。Admin 依 `ADMIN_TWITCH_LOGINS`／`ADMIN_USER_IDS` 判定；Mock 或 dev-login 下 `u_shroud` 為示範管理員。實況主另回傳缺少的 scopes；無有效 token 時列出完整需求。
- `POST /auth/mock/login` → `AuthStatus`，簽發 `u_shroud` Cookie（實況主兼 Admin）。僅 `DATA_BACKEND=mock` 或 `ENABLE_DEV_LOGIN=true` 開放，其餘 `404`；不會因此開放 DB Simulator。
- `GET /auth/twitch/login`：query 選填 `force_verify=false`。建立 `tw_oauth_state`，以 `TWITCH_LOGIN_SCOPES`（預設空）`302` 導向 Twitch。
- `GET /auth/twitch/authorize-broadcaster`：須先登入；以 `force_verify=true` 與 `TWITCH_BROADCASTER_SCOPES` 導向 Twitch。未登入導向前端 `?auth_error=login_required`。
- `GET /auth/twitch/callback`：query `code`、`state`（成功回呼所需）；Twitch 拒絕時可帶 `error`、`error_description`。驗證 state Cookie、交換 token、取得 Helix 使用者後簽發 session。
  - 一般登入保留既有 `is_broadcaster`（新帳號為 false），保存 `login_token`，導向 `?auth=success`。
  - 實況主授權設 `is_broadcaster=true`，保存 `broadcaster_token` 並保留登入 token；有 refresh token 時加密存入 DB，含 granted scopes／到期時間；嘗試訂閱 EventSub，導向 `?auth=broadcaster_authorized&eventsub=<status>`。
  - 失敗清除 state Cookie，導向 `?auth_error=...`，例如 `invalid_state`、`twitch_oauth_failed`。OAuth 未設定時導向 `?auth_error=twitch_not_configured`。
- `POST /auth/broadcaster/revoke`：須登入。撤銷 broadcaster token（含 DB 備援）、刪除 DB token、盡力刪除訂閱，設 `is_broadcaster=false`；保留一般登入，回傳 `AuthStatus` 與 `twitch_connections_url`。
- `POST /auth/revoke`：須登入。撤銷所有持有的 OAuth token、清除 DB token／實況主身分與 Cookie，盡力刪除訂閱；回傳未登入 `AuthStatus` 與 `twitch_connections_url`。
- `POST /auth/logout`：只清除 Cookie，回傳未登入 `AuthStatus`，不撤銷 Twitch token。
- `POST /auth/eventsub/sync`：須為登入實況主本人。檢查並補建九類訂閱 → `{status,callback_url,subscribed:[type],already_subscribed:[type],errors:[string]}`；status 含 `not_configured|skipped_non_https|subscribed|partial|failed`。

**Admin 與排程**

- `GET /admin/broadcasters`：Admin 專屬 → `{total,items:[{user_id,user_login,user_name,profile_image_url,token_status,token_expires_at,granted_scopes,missing_scopes,total_events,total_messages,total_streams,last_event_at}]}`。
  - `token_status=active|missing|refresh_failed|revoked`，時間可為 null；`total_events` 排除聊天，聊天另計 `total_messages`。
- `POST /admin/sync-followers`：Admin 專屬；query 選填 `broadcaster_id`，否則同步所有 active 且含 `moderator:read:followers` 的 token。
- `POST /cron/sync-followers`：相同 query／回應，以 `X-Cron-Secret: <secret>` 或 `Authorization: Bearer <secret>` 驗證，不使用登入 Cookie。未設 `CRON_SECRET` 為 `503`，缺少／錯誤密鑰為 `401`。
- 同步回應：`{sync_date,total_broadcasters,succeeded,failed,results:[{broadcaster_id,status:"completed"|"failed",is_baseline,follower_count,gained_count,lost_count,error:null|string}]}`。首次只建基線；HTTP `200` 仍可能包含 failed 頻道。兩階段快照與失敗重試限制見 [後端流程](backend.md#追隨者同步)。

**使用者目錄**

- `GET /users` → `UsersResponse`，取得使用者目錄。
- `GET /users/search` → `UsersResponse`。query 必填 `q`（1–100 字元）；選填 `scope=broadcaster|chatter|initiator`（預設 broadcaster）、`broadcaster_id`、`limit=8`（1–20）。
  - 依 login／display name 模糊搜尋，前綴優先；純空白不回傳選項。
  - broadcaster 查已授權頻道；chatter 查曾發訊息者，可限頻道；initiator 須登入與頻道讀權限（含 Admin），只列非聊天事件的已知發起者。

### 2.2 Dashboard（總覽儀表板 — Tier 3 Broadcaster 專屬，Admin 可跨頻道唯讀檢視）

- `GET /dashboard`：頻道讀權限；query 選填 `broadcaster_id`、`period=7d`。
- 回應：`{broadcaster_id,period,metrics:{total_events:Metric,messages:Metric,followers:Metric,total_subscriptions:Metric},event_activity:[DailyActivity],event_activity_by_type:{<event_type>:[DailyActivity]},recent_events:[EventSummary]}`。
- `DailyActivity={date,label,count}`。`total_events`／`event_activity`／`recent_events` 排除聊天；`event_activity_by_type` 含六類事件，聊天另計於 messages。followers 為期間新增事件數，非當前會員總數。

### 2.3 Message Search & Recursive Thread（訊息搜尋與對話樹 — 三層共用，Guest 唯讀）

- `GET /messages`：公開；query 全選填 `keyword`、`broadcaster_id`、`chatter_id`、`start_date`、`end_date`、`viewer_user_id`、`limit`、`offset`。
  - 回應 `{total,items:[{event_id,message_id,user_id,user_name,color:null|string,broadcaster_id,broadcaster_name,message,reply_to_event_id:null|ID,has_thread,is_collected,occurred_at}]}`。
  - `message_id` 是原始 Twitch 聊天 UUID；舊資料缺 UUID 時退回 `event_id`。EventSub 回覆使用此 ID，不是通知 ID。
  - 非空白 keyword 寫入 Mongo `search_logs`；全站搜尋保存未分頁命中的頻道。
- `GET /messages/{event_id}/thread`：公開；query 選填 `viewer_user_id`。
  - 回應 `{root_event_id,focal_event_id,nodes:[{event_id,reply_to_event_id,depth,user_id,user_name,broadcaster_id,broadcaster_name,message,is_collected,occurred_at}]}`。
  - 向上找根再向下展開整棵樹；DB 依 `depth,occurred_at,event_id` 排序。成功查閱寫入 Mongo `thread_view_logs` 的 root／focal 紀錄。

### 2.4 Event Search（事件查詢與參與度／貢獻統計 — 需登入）

- `GET /events/initiators`：頻道讀權限；query 選填 `broadcaster_id` → `UsersResponse`。只列該頻道非聊天事件的已知發起者（含本人，不含匿名）；無事件為空陣列。
- `GET /events`：須登入；query 全選填 `role=viewer|broadcaster`（預設 viewer）、`viewer_user_id`、`broadcaster_id`、`user_id`、`event_type`、`query`、`start_date`、`end_date`、`limit`、`offset`。
  - viewer 僅查本人發起事件，可跨頻道或以 `broadcaster_id` 篩選；`user_id` 只能省略或本人。
  - broadcaster 需頻道讀權限，可用 `user_id` 篩選發起者；`viewer_user_id` 若提供仍須本人。`query` 搜尋發起者名稱／附帶文字，`event_type` 僅接受五種非聊天事件。
  - 回應 `{total,items:[EventSummary + {is_anonymous,bits:null|int,tier:null|string,gift_total:null|int,is_collected}],statistics:{follow_days,sub_months_est,total_subscriptions,total_bits,total_gifted_subs}}`。
  - 匿名為 `user_id:null,user_name:"Anonymous"`。統計受篩選影響；`follow_days` 依已記錄 follow／unfollow 區段累計、按使用者與頻道分開計算並裁切日期範圍，不是最早追隨距今天數；`sub_months_est` 是訂閱事件數估計，非完整權益／帳務紀錄。

### 2.5 Collections（事件與訊息收藏 — 需登入，僅限本人）

- `GET /collections`：query 選填 `user_id`、`event_type=all|message|follow|sub|sub_end|cheer|gifting_sub`（預設 all）、`sort=collected_at|occurred_at|broadcaster`（預設 collected_at）。
  - 回應 `{total,items:[EventSummary + {collected_at,has_thread,is_collected,message:null|string}]}`。時間排序由新到舊，broadcaster 依頻道名稱遞增。
- `POST /collections`：body `{user_id,event_id}` → `{user_id,event_id,status:"in_collection",collected_at}`。重複或重收藏更新狀態／時間，不增加列數。
- `DELETE /collections/{event_id}`：query 選填 `user_id` → 相同結果形狀，`status:"removed"`、`collected_at` 可為 null。軟移除且可重複；收藏者不必是事件發起者。

### 2.6 Keyword Tracking（關鍵字追蹤 — 需登入，僅限本人）

- `GET /keywords`：query 選填 `user_id` → `{summary:{tracked_keywords,total_matches,matches_today},items:[KeywordItem]}`。
- `KeywordItem={keyword_id,user_id,keyword,broadcaster_id:null|string,broadcaster_name:null|string,status,created_at,total_matches,today_matches,latest_matches:[{event_id,user_name,message,occurred_at}]}`。
- `POST /keywords`：body `{user_id,keyword,broadcaster_id?}`；頻道選填／null 代表全站 → `201 KeywordItem`。
- `PATCH /keywords/{keyword_id}`：body `{user_id,status:"active"|"paused"}` → `KeywordItem`。
- `DELETE /keywords/{keyword_id}`：query 選填 `user_id` → `KeywordItem`（`status:"deleted"`）；DB 實體 DELETE，之後可重建。
- keyword 去前後空白且不可空，比對忽略大小寫；相同使用者／頻道／關鍵字重複為 `409`。暫停仍顯示匹配。計數欄位為項目的 `today_matches`、summary 的 `matches_today`，不是 `match_count`。

### 2.7 Stream Management（直播場次與自訂 Tag 管理 — Tier 3 Broadcaster 專屬）

GET 具頻道讀權限（含 Admin）；寫入限實況主本人與同頻道資源。場次僅由 EventSub 建立／更新／結束，沒有 `POST /streams` 或 `PATCH /streams/{stream_id}`。

- `GET /streams`：query 選填 `broadcaster_id`、`tag_id` → `{total,items:[Stream]}`。
- `Stream={stream_id,broadcaster_id,broadcaster_name,title,stream_category,started_at,ended_at:null|datetime,vod_status,tags:[Tag],message_count,cheer_bits,new_follows,new_subs}`。
- `GET /tags`：query 選填 `broadcaster_id` → `{total,items:[Tag]}`。
- `Tag={tag_id,broadcaster_id,tag_name,description,updated_at}`。
- `POST /tags`：body `{broadcaster_id,tag_name,description?}`（description 預設 `""`）→ `201 Tag`。
- `PUT /tags/{tag_id}`：body `{broadcaster_id,tag_name,description?,expected_updated_at}` → `Tag`。須傳最近讀到的 `updated_at`；版本過期 `409`，重新讀取後再編輯。名稱 trim 後不可空，同頻道重名 `409`。
- `DELETE /tags/{tag_id}`：query 選填 `broadcaster_id` → `{ok:true,tag_id}`；刪除標籤及場次關聯。
- `POST /streams/{stream_id}/tags`：body `{broadcaster_id,tag_id}` → 更新後 `Stream`。
- `DELETE /streams/{stream_id}/tags/{tag_id}`：query 選填 `broadcaster_id` → 更新後 `Stream`。跨頻道標籤指派／移除為 `400`。

### 2.8 Analytics & Channel Interaction Extensions（頻道互動分析 — Tier 3 Broadcaster 專屬）

均需頻道讀權限（含 Admin）；除時間軸外 query 皆可選填 `broadcaster_id`。

- `GET /analytics/overview`：另選填 `period=7d` → `{broadcaster_id,period,metrics,daily_messages,daily_follows,daily_bits,subscription_distribution,gift_stats,event_distribution,today,yesterday,follower_changes}`。
  - metrics 為 Dashboard 四項加 `total_bits:{value:null|int,change_pct:null|float}`、`avg_messages_per_day:{value,change_pct}`。
  - daily_messages／daily_follows 為 `[{date,label,count}]`，daily_bits 為 `[{date,label,bits:null|int}]`。
  - subscription_distribution 為 `[{tier,tier_code:null|string,count}]`；gift_stats 為 `{total_gifted,top_gifter,top_gifter_count,avg_gift_batch}`，無數量／可辨識贈送者時對應值可為 null，不補展示值。
  - total_gifted 按份數加總，avg_gift_batch 為每筆贈訂事件平均份數；層級依紀錄統計。event_distribution 為 `[{event_type,count}]`，today／yesterday 為 `{messages,events,bits,subscriptions,follows}`。
  - 指標僅代表選定期間收錄事件，不是當前會員總數或金額。
- `GET /analytics/followers/changes`：另選填 `period=7d` → `{broadcaster_id,period,new_followers:[FollowerEntry],lost_followers:[FollowerEntry],net_change}`；overview 內嵌同形狀。
  - `FollowerEntry={event_id,user_id,user_name,occurred_at}`；DB 讀取排程寫入的 `follower_daily_change`，非即時 unfollow。
- `GET /analytics/stream-timeline/{stream_id}`：選填 `bucket_minutes=5`（1–1440）→ `{stream_id,bucket_minutes,buckets:[Bucket],highlights:[Bucket]}`。
  - `Bucket={started_at,message_count,reply_count,cheer_bits,new_subs,new_follows,is_highlight}`，包含空區間；高光分數為訊息＋回覆＋Bits/100＋新訂閱×3＋新追隨，達非零峰值 80% 標為高光。
- `GET /analytics/tag-performance` → `{broadcaster_id,tags:[PerformanceItem],categories:[PerformanceItem]}`；項目含 `tag_id`／`tag_name` 或 `stream_category`、`stream_count,messages_per_hour,reply_rate,average_bits,average_new_subs`。
- `GET /analytics/top-interactors`：另選填 `period=30d` → `{broadcaster_id,period,items:[{user_id,user_name,message_count,replies_received,bits,gifted_subs,score}]}`；score＝訊息＋收到回覆×2＋Bits 每滿 100 的點數＋贈訂×5。
- `GET /analytics/behavior-insights` → `{broadcaster_id,trending_searches:[{keyword,count}],hot_threads:[{root_event_id,message,view_count}]}`。Mongo 行為紀錄彙總，各前十名；熱門對話按 root 彙總。
- 相容別名：`/analytics/interactions`＝behavior-insights；`/analytics/streams/{stream_id}/timeline`＝stream-timeline。

### 2.9 EventSub Webhook 端點

- `POST /webhooks/eventsub`：不用登入 Cookie；body 為 Twitch `{subscription,event,challenge?,notification_id?}`，類型優先取 `Twitch-Eventsub-Subscription-Type`，其次 `subscription.type`。支援九類型／版本見 [後端訂閱表](backend.md#eventsub-webhook)。
  - `Twitch-Eventsub-Message-Type=webhook_callback_verification` → `200 text/plain` challenge（缺 challenge 為 `400`）。
  - `notification`（或省略）→ `WebhookResult={status:"accepted",duplicate,event_id:null|ID,stream_id:null|ID}`；互動事件回 event_id，場次事件回 stream_id。
  - `revocation` → `200 {"status":"revoked"}`，確認接收；DB token 狀態保持原值。
  - 設定 webhook secret、完整 OAuth 憑證或公開 base URL 時強制 HMAC-SHA256；請求帶 signature 時亦驗簽。須提供 Message-Id／Message-Timestamp／Message-Signature，以原始 body 驗證，缺漏或不符為 `403`。**目前沒有 timestamp 年齡驗證。**
  - header Message-Id 優先於 notification_id 去重；皆無則產生新 ID，無法辨識重送。成功才記錄去重鍵；重送回原結果。
  - stream.online 建場，缺標題／分類時嘗試 Helix 補齊；channel.update 改進行中場次；stream.offline 寫 ended_at。訊息回覆父節點須已存在且同頻道（`404`／`400`）。
- `POST /simulator/emit`：僅 `DATA_BACKEND=mock`（否則 `404`），不要求登入；回傳 `WebhookResult`。
  - 必填 body：`broadcaster_id`、`subscription_type`（chat.message、follow、subscribe、subscription.end、subscription.gift、cheer 均帶 `channel.` 前綴，另有 `stream.online`／`stream.offline`；不含 channel.update）。
  - 選填：`user_id,message,color,reply_to_event_id,tier,total`（1–100）、`bits`（1–1000000）、`is_gift=false,is_anonymous=false,title,game_name,notification_id`。
  - 真實事件與負載測試應使用簽章 Webhook；測試流程見 [testing.md](testing.md)，效能證據見 [performance-concurrency.md](performance-concurrency.md)。

### 回應與錯誤

一般成功 `200`；建立關鍵字／標籤 `201`；OAuth `302`。錯誤為 `{"detail":...}`（驗證錯誤可為陣列）：

- `400`：領域輸入錯誤、跨頻道標籤／訊息回覆、無效 Webhook 類型／challenge、Admin 未指定檢視頻道。
- `401`：未登入存取受保護端點，或 cron 密鑰缺漏／錯誤。
- `403`：存取他人個人資料／頻道、未授權實況主操作、非 Admin 或 Webhook 簽章錯誤。
- `404`：資源不存在（他人的關鍵字亦回 `404`），或開發登入／Simulator 未啟用。
- `409`：重複關鍵字／同頻道標籤名、標籤版本過期。
- `422`：缺少必填欄位、錯誤列舉／日期、分頁或數值超界。
- `503`：資料庫不可用，或 cron secret 未設定。沒有硬刪除歷史事件的 API。

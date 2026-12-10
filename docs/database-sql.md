# Twitch Witch：資料庫設計與核心查詢

## 1. 範圍與規格優先順序

本文件說明 PostgreSQL 16 的 **17 張正規化資料表**、完整性觸發器、獨立效能索引、MongoDB 7 行為紀錄與追隨者版本化快照桶、可重複種子資料，以及 Q1–Q10 的可執行查詢與整合測試。本專案已於根目錄整合 `docker-compose.yml`，可直接啟動 PostgreSQL 16 與 MongoDB 7。

欄位與刪除規則以現行 `db/schema.sql` 的明確 DDL 要求為準，功能語意依 `docs/api-contract.md`，並參考原始 `data_dictionary.tex`、`EventSub-Webhook-Events.md`。原始資料字典的 `twitch_user`／`broadcaster` 在此合併為 `users`；數字型平台 ID 改為 `VARCHAR(64)`。使用者透過基本 Twitch OAuth 登入（`GET /api/auth/twitch/callback`，`intent = "login"`）時，後端透過 `upsert_twitch_user` 寫入或更新 `users`（填入 `profile_image_url`，新使用者為 `is_broadcaster = FALSE` 之 Tier 2 Viewer，既有已授權實況主則保留原 `is_broadcaster` 狀態）；僅於使用者明確完成實況主授權（`GET /api/auth/twitch/authorize-broadcaster`，Tier 3）後才將 `is_broadcaster` 設為 `TRUE`。原始規格中其餘未實作的 VOD、Shared Chat、moderation 與事件來源欄位，不假裝已有保存。

API 邊界注意事項：

- `users.login`／`display_name` 對應 API 的 `user_login`／`user_name`，後端負責命名轉換。
- ID 一律輸出字串；API 範例中的數字不應被前端強制轉型。
- `message_event.twitch_chat_message_id VARCHAR(128) UNIQUE` 保存 Twitch 聊天 UUID。Q1 的 `message_id` 優先回傳此欄位，舊資料才退回 `event_id`；不與傳輸通知 ID 混用。
- `tracked_keyword.status` 只有 `active`／`paused`；刪除追蹤採 `DELETE`，不可寫入 `deleted`。
- 資料庫不保存 `collection_status`、`vod_status`；不得將推定值當成來源資料。
- `occurred_at`、`sub_end_event.ended_at` 在沒有來源精確時間時是專案採用的通知／觀測時間；`stream.ended_at` 亦不代表 Twitch 提供的精確下播時間。

## 2. PostgreSQL：17 張資料表

所有時間點使用 `TIMESTAMPTZ`，查詢／展示統一轉成 UTC ISO 8601。`users`、`tag`、`collects`、`broadcaster_oauth_token` 的 UPDATE 會由觸發器更新 `updated_at`；其餘預設時間僅在 INSERT 時產生。

| # | 資料表 | 主鍵與關聯 | 主要內容及約束 |
|---|---|---|---|
| 1 | `users` | `user_id`；`login` 唯一 | 顯示名稱、頭像（`profile_image_url`，使用者透過 Twitch OAuth 登入時由 `upsert_twitch_user` 寫入；`broadcaster_authorize` 設 `is_broadcaster = TRUE`）、實況主種類與角色旗標；匿名事件不建立假使用者 |
| 2 | `webhook_message` | `twitch_message_id` | 通知種類、訂閱種類、接收時間與可選 payload hash；傳輸層去重 |
| 3 | `stream` | `stream_id` → `users` | 標題、遊戲、開始／結束時間；結束不可早於開始；另有 `(stream_id,broadcaster_id)` 唯一鍵 |
| 4 | `tag` | `tag_id` → `users` | 非空標籤名、說明及版本時間；同頻道名稱唯一；另有 `(tag_id,broadcaster_id)` 唯一鍵 |
| 5 | `stream_tag` | `(stream_id,tag_id)` | 兩個含 `broadcaster_id` 的複合 FK，確保 M:N 標記不跨頻道 |
| 6 | `event` | `event_id` → 頻道／發起者／場次／通知 | 六種事件 supertype（`message`, `follow`, `sub`, `sub_end`, `gifting_sub`, `cheer`）；`user_id`、`stream_id`、通知可空；通知 ID 唯一 |
| 7 | `message_event` | `event_id` → `event` | 可空且唯一的 Twitch 聊天 UUID、非空文字、顏色；父訊息直接參照 `message_event(event_id)`，不可指向自己 |
| 8 | `follow_event` | `event_id` → `event` | 必填 `followed_at`；允許同人重複追隨事件 |
| 9 | `sub_event` | `event_id` → `event` | tier ∈ `1000/2000/3000`；是否受贈；累計及期間月數 ≥ 1，連續月數可空或 ≥ 0 |
| 10 | `sub_end_event` | `event_id` → `event` | 合法 tier、必填到期觀測時間 |
| 11 | `gifting_sub_event` | `event_id` → `event` | 本次份數 > 0，累計份數可空或 ≥ 本次；匿名旗標 |
| 12 | `cheer_event` | `event_id` → `event` | Bits > 0、附帶文字可空字串、匿名旗標 |
| 13 | `collects` | `(user_id,event_id)` | 收藏／更新時間，狀態為 `in_collection` 或 `removed` |
| 14 | `tracked_keyword` | `keyword_id` → 使用者／可選頻道 | 非空關鍵字、active／paused；NULL 頻道代表全站 |
| 15 | `broadcaster_oauth_token` | `broadcaster_id` → `users`（`ON DELETE CASCADE`） | 實況主 Fernet 加密之 `access_token_enc`、`refresh_token_enc`、`granted_scopes TEXT[]`、`expires_at` 與 `status`（`active`／`revoked`／`refresh_failed`），供 v2 背景排程自動換發 token（不需實況主手動重授權） |
| 16 | `follower_sync_run` | `run_id`；`broadcaster_id` → `users`（`ON DELETE CASCADE`） | 每日追隨者同步作業執行紀錄（`sync_date`、`is_baseline`、`status` ∈ `running/completed/failed`、`follower_count`、`gained_count`、`lost_count`、`started_at`、`completed_at`、`error_message`） |
| 17 | `follower_daily_change` | `(broadcaster_id, sync_date, follower_user_id, change_type)`；雙 FK → `users`（`ON DELETE CASCADE`） | 每日追隨快照差異明細（`change_type` ∈ `followed/unfollowed`、`followed_at`、`detected_at`）；複合主鍵配合 `ON CONFLICT DO NOTHING` 確保崩潰重試冪等不重複 |

`tracked_keyword` 的唯一 expression index 為：

```sql
CREATE UNIQUE INDEX uq_tracked_keyword_scope
ON tracked_keyword (user_id, COALESCE(broadcaster_id, ''), lower(keyword));
```

因此同一人的同頻道或全站追蹤，不會因大小寫或 NULL 範圍而重複。輸入的前後空白不會自動改寫，API 應先 trim；空白檢查採規格指定的 `btrim`。

### 2.1 TA 回饋與完整性修正

1. **Tag 與套用關聯分離**：`tag` 保存頻道自訂標籤，`stream_tag` 僅保存套用關係。兩組複合 FK 同時驗證場次及標籤的頻道。
2. **訊息回覆 FK 修正**：直接參照 `message_event`，不能回覆 Cheer 等其他事件。觸發器拒絕跨頻道回覆、自指與可見的祖先循環；Q2 另有 path guard，避免異常循環讓遞迴不終止。
3. **Subtype 與匿名檢查**：六張 subtype 的 INSERT／UPDATE 都檢查 supertype 的種類。一般 subtype 必須有發起者；Cheer／Gift 必須符合「匿名 ⇔ user_id 為 NULL」。
4. **交易內完整事件**：延遲 constraint trigger 允許先插入 `event`、再插入正確 subtype，但禁止提交缺少 subtype 的事件，也禁止單獨刪除 subtype 而留下 supertype。六種互斥種類搭配 subtype 主鍵，確保每筆事件恰有一個正確 subtype。
5. **防止繞過子型驗證**：事件 ID、種類、頻道與發起者不允許事後任意更換；subtype ID 亦不可搬移。這可避免改寫父資料後破壞既有匿名／回覆關係。
6. **收藏與標籤併行操作**：收藏以 `ON CONFLICT DO UPDATE` 取得 row lock，涵蓋第一次收藏的競爭；Tag 以 `expected_updated_at` 實作樂觀鎖。
7. **不提供歷史事件硬刪除 API**：DDL 仍保留本次要求的 CASCADE／SET NULL 管理語意，不能將它當成一般使用者可操作的刪除權限。

新增事件必須放在同一交易：

```sql
BEGIN;
INSERT INTO event (event_id, broadcaster_id, user_id, event_type, occurred_at)
VALUES ('example_event', 'u_shroud', 'u_viewer1', 'message', NOW());
INSERT INTO message_event (event_id, message)
VALUES ('example_event', 'GG!');
COMMIT;
```

### 2.2 刪除與來源語意

- 刪除頻道使用者會 CASCADE 到其場次、標籤及事件；刪除事件會 CASCADE subtype 與收藏。
- 刪除發起者會將歷史 `event.user_id` 設為 NULL，而不是刪除事件；刪除場次或 Webhook 紀錄，也只清空事件的對應 FK。
- **原本非匿名但帳號已刪除**與**來源本來就匿名**不同：前者保留 subtype 的原匿名旗標，允許 FK 清理，不能從 `user_id IS NULL` 單獨推定來源匿名。此例外是指定 `ON DELETE SET NULL` 的必要結果；重新寫入 subtype 仍須通過其發起者規則，唯一維護例外是已刪除父訊息所觸發的純回覆 FK 清理。
- 刪除父訊息時，直接子訊息的 `reply_to_event_id` 設為 NULL；刪除標籤只移除套用關聯，不刪除場次。
- `unfollow` 不是官方 EventSub 事件，因此已自 `event` subtype 移除；每日新增與退追差異改由排程同步比對後寫入 `follower_daily_change`（並於 `follower_sync_run` 記錄執行狀態）。
- Gift 份數、Bits 與 tier 不是金額。Gift 和受贈者 Subscribe 不可相加當作兩倍訂閱；`cumulative_total` 不可跨事件加總。
- `sub_event` 的月數預設值是展示模型的起始值；分享續訂訊息不等於完整續費帳單。
- `event.stream_id` 允許 NULL；事件可能在線下發生。場次配對與同頻道判定由接收端處理；只有 `stream_tag` 使用複合頻道 FK。
- `webhook_message` 目前是去重 metadata，不是完整耐久 inbox；沒有 payload／processing_status，不可宣稱已完成生產用重試處理。

## 3. 索引與效能比較

已以 120,000 筆事件完成索引前後實測；完整方法、真實計畫、加速比與併行交易測試見
[`performance-concurrency.md`](performance-concurrency.md)。本文件 Q1–Q10 是資料庫教學查詢；
HTTP adapter 為符合既有 Mock 契約，另實作空頁總數、日期含尾日與高光計分等語意。

`schema.sql` 包含 PK／UNIQUE 所需的完整性索引。`indexes.sql` 獨立提供：

| 索引 | 欄位／用途 |
|---|---|
| `idx_message_event_trgm` | `pg_trgm` GIN (`message gin_trgm_ops`)；Q1/Q5 的 ILIKE 子字串搜尋 |
| `idx_event_broadcaster_occurred` | 頻道、時間 DESC；Q1/Q3/Q6/Q9 |
| `idx_event_broadcaster_type_occurred` | 頻道、種類、時間 DESC；事件種類篩選 |
| `idx_event_user_occurred` | 發起者、時間 DESC；Viewer 查詢 |
| `idx_event_stream_occurred` | 場次、時間；Q7/Q8 |
| `idx_message_reply_to` | 非 NULL 父訊息；Q1 has_thread／Q2／Q9 |
| `idx_collects_user_status_time` | 使用者、狀態、收藏時間 DESC；Q4 |
| `uq_tag_broadcaster_lower_name` | 同頻道標籤名不分大小寫唯一 |

先執行 schema 與 seed，但不要傳 `--apply-indexes`；記錄 `EXPLAIN (ANALYZE, BUFFERS)`，再套用 indexes、`ANALYZE` 並以相同參數重測。`pg_trgm` 需要安裝 extension 的權限。短於三字元或過度常見的字串不保證使用 GIN，不能強迫 planner 後宣稱自然加速。

`uq_tag_broadcaster_lower_name` 是額外完整性保護，不是純效能索引；正式寫入 Tag 前應套用它，基準測試則使用不含大小寫碰撞的固定資料。腳本中的 `IF NOT EXISTS` 支援重複套用索引，但不會自動修改同名錯誤定義。

## 4. MongoDB 行為紀錄與追隨者版本化快照（Versioned Bucket Pattern）

MongoDB 不保存關聯式核心事件，僅保存應用程式實際搜尋／點閱行為，以及每日追隨者全量比對用之版本化快照。`mongo_init.js` 使用目前選取的資料庫，建立四個 collection 及索引；Python `init_mongo()` 使用相同設定。兩者可重複執行，不清空既有文件；目前不設定 TTL 或強制 JSON Schema validator。

### `search_logs`

```javascript
{
  _id: "seed_search_000001",        // 正式寫入亦可用 ObjectId
  user_id: "u_gamer99",            // 未識別使用者可為 null
  broadcaster_id: "u_pokimane",    // 全站搜尋可為 null
  keyword: " gg ",                 // 原始搜尋字詞
  keyword_norm: "gg",              // Phase 5 正規化字詞
  viewer_user_id: "u_gamer99",      // API 視角（user_id 保留供 Q10 相容）
  result_broadcaster_ids: ["u_pokimane"], // 未分頁結果的頻道集合
  searched_at: ISODate("2026-11-06T06:01:00Z"),
  result_count: 2
}
```

索引：`(broadcaster_id, searched_at DESC)`、`(searched_at DESC, keyword)`。

### `thread_view_logs`

```javascript
{
  _id: "seed_thread_000001",
  user_id: "u_gamer99",
  viewer_user_id: "u_gamer99",
  broadcaster_id: "u_shroud",
  root_event_id: "ev_msg_1",
  focal_event_id: "ev_msg_2",
  viewed_at: ISODate("2026-11-05T06:01:00Z")
}
```

索引：`(broadcaster_id, viewed_at DESC)`、`(root_event_id, viewed_at DESC)`、`(viewed_at DESC)`。

### `follower_snapshot_meta`（Versioned Bucket Pattern 指標文件）

```javascript
{
  _id: "u_shroud",                  // broadcaster_id
  active_gen: 2,                    // 目前生效快照世代號（單一文件原子切換指標）
  last_sync_date: "2026-11-05",     // 最近成功同步之 UTC 日期
  total_followers: 12450,
  updated_at: ISODate("2026-11-05T06:00:00Z")
}
```

索引：`idx_follower_meta_sync_date`（`last_sync_date DESC`）。

### `follower_snapshot_buckets`（Versioned Bucket Pattern 分桶資料）

```javascript
{
  broadcaster_id: "u_shroud",
  gen: 2,                           // 對應 active_gen 之世代號
  bucket: 0,                        // 每桶最多 5,000 筆追隨者，避免觸及 MongoDB 16MB 單文件上限
  followers: {
    "u_viewer1": {
      login: "viewer1",
      display_name: "Viewer1",
      followed_at: "2026-11-01T00:00:00Z"
    }
  }
}
```

唯一索引：`uq_follower_bucket_broadcaster_gen_idx`（`(broadcaster_id, gen, bucket)`）。兩階段崩潰安全同步流程：先寫入 `gen = active_gen + 1` 新世代分桶 → 於單一 PostgreSQL ACID 交易寫入 `follower_daily_change`（`ON CONFLICT DO NOTHING`）與 `follower_sync_run` → 最後原子更新 `follower_snapshot_meta.active_gen` 並清除舊世代分桶。

後端需寫入 BSON Date，而不是日期字串；thread 必須先透過 Q2 得到 canonical root。MongoDB 不提供跨 PostgreSQL 的 FK，寫入端須檢查事件／頻道存在並遵守存取權限。使用者行為不是觀看時長或同時在線人數。

## 5. 十項 Core Queries

Q1–Q5 是操作型查詢，Q6–Q9 是關聯式分析，Q10 是 MongoDB aggregation。SQL 均位於 `db/queries.sql`，以 `-- name: Q1` 等名稱分段；`db/queries.py` 的 `load_queries()` 可直接載入。

### 5.1 執行方式與共同約定

```python
from db.queries import load_queries

queries = load_queries()
rows = conn.execute(queries["Q1"], {
    "keyword": "clutch",
    "broadcaster_id": "u_shroud",
    "chatter_id": None,
    "start_date": None,
    "end_date": None,
    "viewer_user_id": "u_viewer1",
    "limit": 30,
    "offset": 0,
}).fetchall()
```

- 所有 `%(<name>)s` 都是 psycopg 綁定參數，**不可使用 Python `%`、f-string 或字串拼接代入使用者輸入**。含字面百分比的 SQL 使用 `%%`。
- 可選條件用 `None`，時間區間統一 `[start_date, end_date)`。
- 後端必須驗證角色與身分所有權，不能信任請求自己聲稱的 `broadcaster_id`。
- SQL 呼叫端負責驗證 `limit` 為 1–100、`offset ≥ 0`、合法 sort、正整數 bucket_minutes、有效時間範圍。Mongo pipeline 函式已檢查時區、時間先後及 limit。
- Q1/Q3/Q4 的 `COUNT(*) OVER()` 在非空頁提供總數；超出範圍的空頁沒有總數列。若 API 必須回報空頁的正確總數，需另執行相同篩選的 count，不能把空頁一律當成零筆。

### Q1：訊息搜尋

參數：`keyword, broadcaster_id, chatter_id, start_date, end_date, viewer_user_id, limit, offset`。

連接訊息、事件與名稱；支援全站或頻道搜尋、發言者與時間條件。關鍵字採不分大小寫的**字面子字串**搜尋，跳脫 `%`、`_`、反斜線。回傳 `has_thread`、個人 `is_collected` 與分頁總數。排序為時間 DESC、事件 ID，避免相同時間分頁不穩定。

### Q2：遞迴完整對話樹

參數：`event_id, viewer_user_id`。

`WITH RECURSIVE` 先從 focal node 向上找 root，再向下遍歷所有分支。因此從葉節點進入也能看到兄弟分支。回傳 root／focal ID、節點深度、父訊息、發言者與收藏狀態。path array 防止異常循環無限展開；不存在的事件回空結果。點閱紀錄以 root 分組，而不是把每個 focal node 當成不同串。

### Q3：角色範圍內的事件與貢獻

參數：`role, viewer_user_id, broadcaster_id, event_type, query, start_date, end_date, limit, offset`。

Viewer 僅查詢自己可識別的發起事件；Broadcaster 僅查指定頻道，包含匿名支持。排除 message，支援名稱／Cheer 文字搜尋。以 window aggregate 計算篩選後、分頁前的 Bits、Gift 份數及 Subscribe 次數，月數取觀測到的最大值作估計。Gift 與 Sub 分開統計；無效角色回空結果。`follow_days` 涉及完整追隨狀態，這個查詢不假裝可從缺漏紀錄精確推算。

### Q4：個人收藏與交易寫入

參數：`user_id, event_type, sort, limit, offset`。

只讀取 `in_collection`，可依收藏時間／事件時間／頻道排序。寫入 companion statements：

- `collect_add(user_id,event_id)`：首次 INSERT；衝突時 row lock + 恢復 `in_collection`，更新收藏時間。
- `collect_remove(user_id,event_id)`：改為 `removed`，保留原紀錄。
- `tag_update(tag_id,broadcaster_id,tag_name,description,expected_updated_at)`：同頻道且版本符合才更新；零列表示過期版本或所有權不符，API 可轉成 409／404。

收藏的 SELECT FOR UPDATE 只能鎖既有列，無法單獨解決首次插入競爭，因此採用唯一鍵 + UPSERT。測試以四個連線同時寫入八次，確認最後只有一列。

### Q5：關鍵字追蹤與命中

參數：`user_id, today_start, today_end`；後兩者為 UTC 日界線。

對每筆追蹤以 LATERAL aggregate 計算範圍內總命中、當日命中及最近五則；NULL 頻道代表全站，零命中也保留。paused 不再代表主動通知，但歷史搜尋統計仍可顯示。API 摘要可加總各 keyword 的命中量；同一訊息命中多個 keyword 時會重複，不能稱為不重複訊息數。

### Q6：頻道 Dashboard／Overview

參數：`broadcaster_id, start_date, end_date`，使用 UTC 午夜邊界。

統計事件、訊息、新追隨／取消追隨／淨增、Subscribe 次數及 Bits；以等長前期計算事件總數變化百分比，前期零筆回 NULL，避免除零。產出每日零填補時間序列、事件分佈與追隨變化明細。零填補只方便畫圖，不能證明當天完整收錄或真的零互動。

### Q7：單場直播互動時間軸

參數：`stream_id, bucket_minutes, as_of`。

`date_bin` 以場次起點對齊固定分鐘桶，`generate_series` 補足空桶。統計訊息、回覆、Bits、新追隨、新訂閱；末端採結束時間與 as_of 的較早者。訊息或 Bits 正值且至少全桶平均的兩倍時標示 highlight。as_of 必須明確傳入，避免不同執行時間改變比較結果。

### Q8：Tag／遊戲分類成效

參數：`broadcaster_id, as_of`。

**先按場次聚合，再連接標籤**，避免事件 × 標籤 × 回覆的 fan-out 重複計數。依 tag／game_name 計算場次數、每小時訊息、回覆比例、場均 Bits、場均新訂閱；未標記場次保留在 NULL tag。多標籤場次各自貢獻到每個 tag，不能再把不同 tag 的結果直接相加成全頻道總計。零訊息／零時數的比率回 NULL。

### Q9：核心互動觀眾榜

參數：`broadcaster_id, start_date, end_date, limit`。

分別聚合發言／支持與「收到的回覆」，再依使用者合併，避免多回覆放大 Bits／Gift。匿名及已移除身分的事件不歸屬給猜測使用者。期間內回覆到較早訊息時，仍計入原作者引發的互動。

分數 = 發言數 + 2 × 被回覆數 + Bits ÷ 100 + 5 × 贈訂份數。

這是專案展示權重，不是 Twitch 官方評分或消費金額。

### Q10：MongoDB 熱搜與熱門對話串

`db/mongo_queries.py` 提供：

```python
trending_searches(database, start_date, end_date, broadcaster_id=None, limit=10)
hot_threads(database, start_date, end_date, broadcaster_id=None, limit=10)
```

同名加 `_pipeline` 的函式只回傳 aggregation pipeline，可交給其他 Mongo client 執行。

- **熱搜**：時間／頻道 `$match` → `$trim` + `$toLower` → 排除空白與非字串 → 按 keyword `$group` → 次數／不重複已識別使用者／最後搜尋時間 → 排序與 limit。`$toLower` 對 ASCII 的大小寫正規化有明確行為；不宣稱支援完整 Unicode case folding。
- **熱門串**：時間／頻道 `$match` → 按 `(broadcaster_id,root_event_id)` 分組 → 點閱次數／不重複已識別使用者／最後點閱時間 → 排序與 limit。不同 focal node 合併到同一 root。
- 未識別使用者的操作仍算次數，不算獨立使用者；不同頻道不混算。`broadcaster_id=None` 表示不加篩選，包含全站搜尋紀錄；指定頻道則不含全站紀錄。
- 主要排序相同時以 keyword 或頻道／root ID 固定排序，結果可重現。

## 6. 固定種子資料

| 項目 | 內容 |
|---|---|
| 實況主 | `u_shroud`、`u_pokimane`、`u_xqc` |
| 觀眾 | `u_viewer1`、`u_gamer99`、`u_chatfan`、`u_nightowl`、`u_subking` |
| 場次 | `st_101`、`st_102`、`st_103`、`st_104`（`u_xqc`） |
| 標籤 | `tag_1` Ranked、`tag_2` Collab、`tag_3` Community、`tag_4` Variety |
| 回覆鏈 | `ev_msg_1 → ev_msg_2 → ev_msg_3 → ev_msg_4`；箭頭表示後者回覆前者 |
| 其他事件 | 另一頻道訊息、Follow、Sub、Sub End、具名／匿名 Cheer 與 Gift（另有 `follower_sync_run` 與 `follower_daily_change` 示範每日追隨差異資料） |
| 收藏／追蹤 | 有效及 removed 收藏；頻道／全站及 active／paused 關鍵字 |
| 合成資料 | 固定 random seed、120 位合成使用者、90 場歷史直播、六種事件及回覆 |

原始 API 契約沒有列出這組 anchor IDs，故以 `db/seed.py` 的明確清單為準。預設固定基準時間為 **2026-11-05 06:00 UTC**（確保 `tests/db/` 測試結果完全可重現）；合成事件分布於此前 30 天，另外兩個 anchor 頻道在次日／第三日。若用於現場 Demo 或助教評分，可傳入 `--base-now`（以當日為基準）或 `--base-date YYYY-MM-DD`（自訂基準日）重新錨定所有種子時間戳，使 Dashboard 與 Analytics 的 7d / 15d / 30d 近期篩選立即可見豐富圖表資料。

| scale | PostgreSQL 事件總數（含 anchors） | search logs | thread views |
|---|---:|---:|---:|
| small | 1,500 | 150 | 75 |
| medium | 25,000 | 2,500 | 1,250 |
| large | 120,000 | 12,000 | 6,000 |

每 5,000 筆事件使用 COPY，依通知 → supertype → subtype 次序寫入，同批交易成功才提交。Anchors 使用 `ON CONFLICT DO NOTHING`；合成事件跳過已存在 ID。MongoDB 使用固定 `_id` 與 bulk upsert。重跑同一 scale 不重複；升級 scale 補足相同固定前綴。降級 scale **不刪除**較大資料，也不修改 PostgreSQL 既有內容；Mongo 只覆寫本 seeder 保留的 `seed_` ID。

請只對專用展示資料庫執行，不與其他 seed 程序並行。`--init-schema` 僅供空資料庫，遇到既有表會失敗而非清空。跨 PostgreSQL／MongoDB 沒有分散式交易；若 Mongo 寫入中斷，可移除 `--init-schema` 後安全重跑。

## 7. 本機驗證與清理

以下帳密僅用於可刪除的本機測試容器，不可沿用到正式部署。需先啟動 Docker，確認埠 55432／57017 及容器名稱未被其他工作使用。若名稱已存在，先確認擁有者，不可直接移除別人的容器。根目錄 `pytest.ini` 已設定 `pythonpath = . backend`，因此各平台執行 `pytest` 皆無須設定 `PYTHONPATH`。

### 🍎 macOS / 🐧 Linux（`zsh` / `bash`）

```bash
docker run -d --name tw_verify_pg \
  -e POSTGRES_USER=twitch -e POSTGRES_PASSWORD=twitch_pw -e POSTGRES_DB=twitch_witch \
  -p 55432:5432 postgres:16-alpine
docker run -d --name tw_verify_mongo -p 57017:27017 mongo:7

# 等到下列 readiness 檢查成功再繼續。
docker exec tw_verify_pg pg_isready -U twitch -d twitch_witch
docker exec tw_verify_mongo mongosh --quiet --eval 'db.adminCommand({ping: 1})'

python3 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r db/requirements.txt

# 驗證 JS 初始化；Python seeder 亦會自行建立相同 collections／indexes。
docker exec -i tw_verify_mongo mongosh --quiet twitch_witch < db/mongo_init.js

.venv/bin/python db/seed.py \
  --pg-url 'postgresql://twitch:twitch_pw@localhost:55432/twitch_witch' \
  --mongo-url 'mongodb://localhost:57017' --mongo-db twitch_witch \
  --scale medium --init-schema --apply-indexes

TW_TEST_PG_URL='postgresql://twitch:twitch_pw@localhost:55432/twitch_witch' \
TW_TEST_MONGO_URL='mongodb://localhost:57017' \
  .venv/bin/python -m pytest tests/db -v

# 重跑驗證：不要再次傳 --init-schema。
.venv/bin/python db/seed.py \
  --pg-url 'postgresql://twitch:twitch_pw@localhost:55432/twitch_witch' \
  --mongo-url 'mongodb://localhost:57017' --mongo-db twitch_witch \
  --scale medium --apply-indexes

# 完成後必須清理；測試失敗且不再調查時亦需清理。
docker rm -f tw_verify_pg tw_verify_mongo
```

### 🪟 Windows（`PowerShell` — 免執行 `Activate.ps1`）

> 💡 注意：Windows PowerShell 不支援 `< db/mongo_init.js` 輸入重導向語法，請改用下方 `Get-Content -Raw ... | docker exec -i ...` 管線傳入，或直接交由 `db/seed.py` 內建的 `init_mongo()` 自動初始化 MongoDB collections 與索引。

```powershell
docker run -d --name tw_verify_pg -e POSTGRES_USER=twitch -e POSTGRES_PASSWORD=twitch_pw -e POSTGRES_DB=twitch_witch -p 55432:5432 postgres:16-alpine
docker run -d --name tw_verify_mongo -p 57017:27017 mongo:7

# 等到下列 readiness 檢查成功再繼續。
docker exec tw_verify_pg pg_isready -U twitch -d twitch_witch
docker exec tw_verify_mongo mongosh --quiet --eval "db.adminCommand({ping: 1})"

python -m venv .venv
.venv\Scripts\python -m pip install --no-cache-dir -r db/requirements.txt

# 驗證 JS 初始化（或省略此行，直接由下方 seed.py 自動呼叫 init_mongo() 初始化）
Get-Content -Raw -Encoding UTF8 db/mongo_init.js | docker exec -i tw_verify_mongo mongosh --quiet twitch_witch

.venv\Scripts\python db/seed.py --pg-url "postgresql://twitch:twitch_pw@localhost:55432/twitch_witch" --mongo-url "mongodb://localhost:57017" --mongo-db twitch_witch --scale medium --init-schema --apply-indexes

$env:TW_TEST_PG_URL="postgresql://twitch:twitch_pw@localhost:55432/twitch_witch"
$env:TW_TEST_MONGO_URL="mongodb://localhost:57017"
.venv\Scripts\python -m pytest tests/db -v
Remove-Item Env:TW_TEST_PG_URL, Env:TW_TEST_MONGO_URL

# 完成後清理測試容器
docker rm -f tw_verify_pg tw_verify_mongo
```

可用 pytest 的 `--pg-url`、`--mongo-url`、`--mongo-db` 或 `TW_TEST_PG_URL`／`TW_TEST_MONGO_URL`／`TW_TEST_MONGO_DB` 改連線；不會讀取 `.env`。

測試覆蓋 17 表與固定資料、六 subtype 的不匹配／匿名負例、數值與唯一約束、跨頻道標籤／回覆、循環、延遲 subtype 完整性、CASCADE／SET NULL、Q1–Q9 精確結果、Q10 grouping／邊界／獨立使用者計數、收藏競爭、Tag 版本衝突及重複種子資料。PostgreSQL 測試各自 rollback；Mongo 測試建立獨立測試 DB 並在結束時移除。併行測試僅短暫提交專用測試使用者，finally 刪除。

資料庫測試實測：PostgreSQL 16／MongoDB 7、medium 25,000 筆事件下 **87 項測試全部通過**；另驗證空 schema 的 small 1,500 筆、medium 重跑不增筆，以及 large 120,000 筆事件／12,000 筆搜尋／6,000 筆點閱。這些是功能與資料量驗證，完整的索引效能比較結論請參閱 [`performance-concurrency.md`](performance-concurrency.md)。

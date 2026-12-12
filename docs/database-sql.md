# 資料庫設計與核心查詢

## 1. 範圍與規格

PostgreSQL 16 保存使用者、場次、事件及交易資料；MongoDB 7 保存行為紀錄與追隨者快照。資料表／刪除規則以 [schema.sql](../db/schema.sql) 為準，HTTP 格式及身份限制見 [API 契約](api-contract.md)。

- PostgreSQL ID 使用字串，不能依 API 範例強制轉成數字。`users.login`／`display_name` 對應 API `user_login`／`user_name`。
- `event_id` 是平台 ID、`twitch_chat_message_id` 是聊天 UUID、`webhook_message.twitch_message_id` 是通知 ID，三者不可混用。API `message_id` 優先回傳聊天 UUID，舊資料才退回事件 ID。
- 時間以 `TIMESTAMPTZ`／BSON Date 保存，API 使用 UTC ISO 8601，前端以 UTC+8 顯示。來源未提供精確時間時使用接收／觀測時間。
- `collection_status`、`vod_status` 是 API 推定值，資料庫未保存正式 VOD 狀態。Shared Chat、moderation 與事件來源欄位也未完整建模。
- 基本 OAuth 更新使用者，不會自行授予主播身份；明確完成主播授權後才啟用 `is_broadcaster`。

## 2. PostgreSQL：17 張表

| 資料表 | 主鍵／主要關聯 | 保存內容 |
|---|---|---|
| `users` | `user_id`；`login` 唯一 | 帳號、顯示名稱、頭像、主播旗標 |
| `webhook_message` | `twitch_message_id` | 通知種類、接收時間與去重 metadata |
| `stream` | `stream_id` → users | 主播、標題、分類、起迄時間 |
| `tag` | `tag_id` → users | 頻道自訂標籤、說明、更新版本 |
| `stream_tag` | `(stream_id, tag_id)` | 場次與標籤的同頻道多對多關係 |
| `event` | `event_id` → 使用者／場次／通知 | 六種事件共通欄位；發起者、場次與通知可空 |
| `message_event` | `event_id` → event | 聊天 UUID、文字、顏色與父訊息 |
| `follow_event` | `event_id` → event | 追隨時間 |
| `sub_event` | `event_id` → event | 訂閱層級、是否受贈及月數 |
| `sub_end_event` | `event_id` → event | 到期層級與觀測時間 |
| `gifting_sub_event` | `event_id` → event | 贈訂份數、層級、匿名狀態 |
| `cheer_event` | `event_id` → event | Bits、附帶文字、匿名狀態 |
| `collects` | `(user_id, event_id)` | 收藏時間、更新時間、`in_collection`／`removed` |
| `tracked_keyword` | `keyword_id` → users | 關鍵字、可選頻道、`active`／`paused` |
| `broadcaster_oauth_token` | `broadcaster_id` → users | Fernet 加密 token、scopes、到期與換發狀態 |
| `follower_sync_run` | `run_id` → users | 每日同步狀態、人數、起迄時間與錯誤 |
| `follower_daily_change` | `(broadcaster_id, sync_date, follower_user_id, change_type)` | 每日新增／流失、原追隨時間與發現時間 |

`users`、`tag`、`collects`、`broadcaster_oauth_token` 更新時以觸發器維護 `updated_at`。資料模型圖：

![PostgreSQL schema](schema-diagram.svg)

### 2.1 完整性與交易

- `stream_tag` 以兩組複合外鍵確認場次與標籤同屬一個頻道。
- 回覆直接參照 `message_event`，拒絕跨頻道、自指及可見祖先循環；遞迴查詢另有 path guard。
- 六種 subtype 必須符合父事件種類。延遲觸發器允許交易內先寫父表，但提交前須有且只有正確的 subtype，不能只刪 subtype 留下父事件。
- 事件 ID、種類、頻道與發起者不允許任意改寫；匿名 Cheer／Gift 以 `user_id=NULL` 表示。
- 收藏使用複合主鍵與 UPSERT 防止重複；Tag 使用 `expected_updated_at` 防止舊版本覆蓋。細節見 [交易與效能分析](performance-concurrency.md)。
- 同一使用者、頻道範圍與不分大小寫的關鍵字不可重複；NULL 頻道也受唯一索引約束：

```sql
CREATE UNIQUE INDEX uq_tracked_keyword_scope
ON tracked_keyword (user_id, COALESCE(broadcaster_id, ''), lower(keyword));
```

新增完整事件須在同一交易：

```sql
BEGIN;
INSERT INTO event (event_id, broadcaster_id, user_id, event_type, occurred_at)
VALUES ('example_event', 'u_shroud', 'u_viewer1', 'message', NOW());
INSERT INTO message_event (event_id, message)
VALUES ('example_event', 'GG!');
COMMIT;
```

### 2.2 刪除與來源語意

- 刪除頻道使用者會連帶刪除其場次、標籤與事件；刪除事件會刪除 subtype 與收藏。系統未提供歷史事件硬刪除 API。
- 刪除發起者保留事件、清空 `event.user_id`；刪除場次／通知也只清空事件對應外鍵。原本匿名與後來刪除帳號不同，不能只看 NULL 判定匿名。
- 刪除父訊息會清空直接子訊息的父 ID；刪除標籤不刪場次。
- 退追改由每日同步處理，差異存入 `follower_daily_change`，狀態存入 `follower_sync_run`。
- Bits、tier、贈訂份數與累計數不是金額。Gift 和受贈 Sub 不能相加當成兩倍訂閱；`cumulative_total` 不可逐筆加總。
- `sub_event` 保存已收錄的訂閱通知與月數。
- 事件可在線下發生，`stream_id` 允許 NULL；事件／場次配對由接收端判斷。
- Webhook 表是去重 metadata，不是具有 payload／處理狀態的耐久 inbox。

## 3. 索引與效能

[indexes.sql](../db/indexes.sql) 宣告 12 個非唯一索引及 1 個標籤唯一索引，另外還有 schema 的主鍵／唯一索引。2026-12-12 的本機副本核對共 37 個：17 個主鍵、8 個其他唯一、12 個非唯一。

本次以 120,000 筆事件、88,342 筆訊息，對完整訊息搜尋、事件搜尋與對話展開做單一索引移除實驗；方法、數字與圖表集中在 [performance-concurrency.md](performance-concurrency.md#4-sql-查詢效能與索引分析)，原始 SQL／樣本／計畫在 [performance-plans.json](performance-plans.json)。

主鍵與唯一索引也會影響速度，本次保持不變；沒有同時移除全部效能索引後將收益歸因於其中一個。`pg_trgm` 需要 extension 權限；短詞或高命中率不保證使用 GIN，不能強迫 planner 後宣稱自然加速。

`IF NOT EXISTS` 只避免重複建立，不會修正同名錯誤定義。索引調整只在隔離測試副本執行，不對現有資料庫套用刪除索引的步驟。

## 4. MongoDB 行為紀錄與追隨快照

[mongo_init.js](../db/mongo_init.js) 與 [init_mongo()](../db/mongo_queries.py) 建立相同的四個 collections／索引，可重複執行，不清空文件；未設定 TTL 或強制 JSON Schema validator。

| Collection | 欄位 | 用途／索引 |
|---|---|---|
| `search_logs` | `keyword`、`keyword_norm`、`user_id`／`viewer_user_id`、`broadcaster_id`、`result_broadcaster_ids`、`searched_at`、`result_count` | 搜尋行為；頻道／時間及時間／關鍵字索引 |
| `thread_view_logs` | `user_id`／`viewer_user_id`、`broadcaster_id`、`root_event_id`、`focal_event_id`、`viewed_at` | 對話點閱；頻道／時間、root／時間及時間索引 |
| `follower_snapshot_meta` | `_id` 為頻道、`active_gen`、`last_sync_date`、`total_followers`、`updated_at` | 有效快照指標；同步日期索引 |
| `follower_snapshot_buckets` | `broadcaster_id`、`gen`、`bucket`、`followers` | 每桶最多 5,000 位；頻道／版本／桶編號唯一 |

`followers` 以使用者 ID 為鍵，保存 `login`、`display_name`、`followed_at`。日誌時間使用 BSON Date；Guest 使用者可為 NULL。搜尋命中頻道取完整結果，不只取當頁；對話點閱以 canonical root 分組。

每日同步先寫新版本快照桶，再於 PostgreSQL 交易寫入差異與執行紀錄，最後切換 `active_gen` 並清理舊桶；失敗處理見 [backend.md](backend.md)。

MongoDB 的跨庫關聯與身份由寫入端檢查。

![MongoDB schema](mongo-schema-diagram.svg)

## 5. Q1–Q10 核心查詢

Q1–Q9 位於 [queries.sql](../db/queries.sql)，Q10 位於 [mongo_queries.py](../db/mongo_queries.py)。它們是報告／資料庫測試的參考查詢，**不是 HTTP Repository 直接執行的同一份 SQL**；空頁總數、日期邊界、指標與高光定義須分別辨認。

### 5.1 執行方式與共同約定

```python
from db.queries import load_queries

queries = load_queries()
rows = conn.execute(queries["Q1"], {
    "keyword": "clutch", "broadcaster_id": "u_shroud",
    "chatter_id": None, "start_date": None, "end_date": None,
    "viewer_user_id": "u_viewer1", "limit": 30, "offset": 0,
}).fetchall()
```

- 使用 psycopg 綁定參數，不以 f-string、Python `%` 或字串拼接代入使用者輸入。
- 參考 SQL 日期採 `[start_date, end_date)`，可選值用 `None`；HTTP 日期／時區規則見 [API 契約](api-contract.md)。
- 呼叫端驗證角色所有權、分頁、排序、bucket 與日期。Q1／Q3／Q4 的 window total 在空頁沒有結果列，不能將其當成零筆；HTTP adapter 另保留精確總數。

| 查詢 | 參數 | 處理與注意事項 |
|---|---|---|
| Q1 訊息搜尋 | `keyword, broadcaster_id, chatter_id, start_date, end_date, viewer_user_id, limit, offset` | 字面子字串搜尋，回傳名稱、對話與收藏旗標；跳脫 `%`、`_`、反斜線 |
| Q2 完整對話樹 | `event_id, viewer_user_id` | 向上找根再向下展開所有分支，包含深度與父 ID；path 防循環 |
| Q3 事件與貢獻 | `role, viewer_user_id, broadcaster_id, event_type, query, start_date, end_date, limit, offset` | Viewer 查本人、Broadcaster 查頻道；統計分頁前 Bits、Gift 與 Sub，月數取觀測最大值估算，不回傳 `follow_days` |
| Q4 收藏 | `user_id, event_type, sort, limit, offset` | 有效收藏與三種排序；write companions 包含新增／取消及 Tag 版本更新 |
| Q5 追蹤命中 | `user_id, today_start, today_end` | 每個詞的總數、當日數與最新五則；跨詞命中可能重複 |
| Q6 Dashboard | `broadcaster_id, start_date, end_date` | 事件／Bits、等長前期變化、每日零填補與追隨差異；零填補不代表完整收錄 |
| Q7 時間軸 | `stream_id, bucket_minutes, as_of` | 以場次起點分桶、補空桶、統計互動與高光；固定 as_of 才能比較 |
| Q8 Tag／分類 | `broadcaster_id, as_of` | 先按場次彙總再連標籤，避免 fan-out；場均數不是總量，多標籤結果不能直接相加 |
| Q9 互動榜 | `broadcaster_id, start_date, end_date, limit` | 分開彙總發言／支持與收到回覆，再合併，避免重複計數；匿名不猜測身份 |
| Q10 熱搜／熱門串 | `start_date, end_date, broadcaster_id=None, limit=10` | 時間／頻道篩選、正規化／分組、次數及不重複使用者、固定排序後取前 N |

Q9 分數為「發言＋2×被回覆＋Bits÷100＋5×贈訂份數」。Q10 的 `trending_searches()`／`hot_threads()` 執行聚合，`_pipeline` 函式產生管線；指定頻道的參考 Q10 不含全站搜尋，正式端點另處理命中該頻道的全站紀錄。

## 6. 種子資料

| scale | PostgreSQL 事件 | 搜尋日誌 | 點閱日誌 |
|---|---:|---:|---:|
| small | 1,500 | 150 | 75 |
| medium | 25,000 | 2,500 | 1,250 |
| large | 120,000 | 12,000 | 6,000 |

固定主播為 `u_shroud`、`u_pokimane`、`u_xqc`；另有五位 anchor 觀眾、120 位合成使用者、90 場合成直播、收藏、追蹤及每日追隨差異。固定對話包括 `ev_msg_1 → ev_msg_2 → ev_msg_3 → ev_msg_4`。

預設基準為 `2026-11-05 06:00 UTC`，合成事件分布於此前 30 天。`--base-date YYYY-MM-DD` 指定日期，`--base-now` 適用近期展示。既有 PostgreSQL 紀錄會跳過；要更換整批日期，使用另一個空展示庫。

產生器以固定 ID／亂數與每批 5,000 筆 COPY 寫入完整事件。PostgreSQL 跳過既有 ID；MongoDB 以固定 seed ID upsert。升級 scale 補足資料，降級不刪除；MongoDB 只更新其保留的種子 ID。生成器目前主要放大兩類行為日誌，不代表已建立大量追隨快照。

只對專用資料庫執行，不與其他 seed 程序並行。`--init-schema` 只供空 schema，`--apply-indexes` 另套索引；跨庫沒有分散式交易，失敗時先查明完成階段再重跑，不清空他人資料。

## 7. 本機驗證與清理

啟動與備份流程見 [README](../README.md)，專用測試庫設定、固定日期 seed 與 pytest 指令見 [testing.md](testing.md)。不要把近期展示資料直接當成固定日期測試資料。

測試涵蓋 schema、Q1–Q10、MongoDB 與重複 seed。效能實驗使用隔離副本，測完恢復索引；只清理本次建立的專用資源。

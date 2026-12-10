# Twitch Witch：混合資料庫整合、交易與併行控制實測

> NTU DB115-1 期末專題。實測日期：2026-11-21。
> 專案現已整合根目錄 `docker-compose.yml` 啟動 PostgreSQL 16 與 MongoDB 7；下方重現指令亦保留獨立拋棄式測試容器流程，以便在乾淨環境重現基準測試。

## 1. 混合儲存架構

```text
Vue／多個瀏覽器分頁
          │ HTTP
          ▼
FastAPI routes → Repository Protocol → DatabaseRepository
                                      ├─ psycopg_pool → PostgreSQL 16
                                      │  使用者、場次、事件與 subtype、收藏、關鍵字、標籤
                                      └─ MongoClient → MongoDB 7
                                         search_logs、thread_view_logs、follower_snapshot_meta、follower_snapshot_buckets
```

- `backend/app/db.py` 以 `RLock` 保護延遲建立的程序內 singleton，避免首次併行請求各自建立 pool/client。
  PostgreSQL 使用 `ConnectionPool(open=True, min_size=1, max_size=16,
  kwargs={"row_factory": dict_row, "connect_timeout": 5})`，借用連線時檢查有效性。
  每個請求取得獨立連線／交易，不共享 cursor；MongoClient 自帶 thread-safe 連線池。
- `DATA_BACKEND` 預設為 **`database`**；`db` 為相容別名。`mock` 明確切換到原本的記憶體實作。
  缺少連線設定或服務失效時不偷偷切回 Mock，以免「成功寫入但其實未保存」。
  `backend/app/config.py` 透過 `load_dotenv(..., override=False)` 載入專案根目錄 `.env`，且程序環境變數優先於 `.env`。
- FastAPI lifespan 結束時呼叫 `close_db_clients()` 關閉兩種 client 並清空 singleton；
  下一次 lifespan 可重新建立。每個 Uvicorn worker 各有 pool，總連線上限須乘上 worker 數。
- `/api/health` 分別執行 PostgreSQL `SELECT 1` 與 MongoDB `ping`。
  任何一方失效皆回傳 `status: "degraded"` 及真實布林值；另一方仍會檢查。
  Mock 的兩個 `true` 只表示模擬服務可用。

### 查詢與識別碼

所有使用者輸入均以 psycopg `%s` 綁定；動態組合僅限程式內預定的欄位與排序。
搜尋使用 `ILIKE`，先跳脫 `%`、`_`、反斜線，保留「字面子字串」語意。
單一 SQL 的 materialized CTE 同時計算未分頁總數、命中頻道及頁面，故超過最後一頁仍有正確 `total`。
`LEFT JOIN collects` 取得個人收藏旗標，`EXISTS` 判斷子回覆。

`message_event.twitch_chat_message_id VARCHAR(128) UNIQUE` 保存 **Twitch 聊天訊息 UUID**；
它與傳輸通知的 `webhook_message.twitch_message_id`、平台內部 `event.event_id` 是三種不同識別碼。
API 回傳的 `message_id` 可直接放進 EventSub `reply.parent_message_id`。沒有原始聊天 UUID
的舊資料才退回 `event_id`；Seed 使用固定 `chat_<event_id>`，同樣能精確回覆。
對話 SQL 先向上追溯 root，再向下展開所有分支，使用 path guard，依 `depth, occurred_at, event_id` 排序。

關鍵字刪除採真正刪除 `tracked_keyword`，因 schema 的狀態僅允許 `active/paused`；
HTTP 刪除回應標示 `deleted`，重新建立可取得新 ID，歷史事件不受影響。
場次與使用者 API 的 `vod_status`、`collection_status` 是展示用推定值，不代表已接上 Twitch 狀態同步。

### MongoDB 行為分析

非空白搜尋寫入 `keyword`、`keyword_norm`、`broadcaster_id`、`result_broadcaster_ids`、
`viewer_user_id`、`result_count`、BSON Date `searched_at`；
`result_broadcaster_ids` 取自完整篩選結果，而非當前頁面。成功查看對話記錄
`root_event_id`、`focal_event_id`、頻道、觀察者與 `viewed_at`。同時保留 `user_id`
欄位以相容 Phase 3 的不重複使用者統計。

`interactions()` 使用 MongoDB aggregation 的 `$match → $group → $sort → $limit`。
全站搜尋僅歸屬於實際命中的頻道；熱搜以正規化關鍵字分組，熱門對話以 root 分組，
再由 PostgreSQL 批次讀取根訊息文字。分析不把不同 focal node 誤當成不同串。

**交易邊界限制：** PostgreSQL 核心寫入是單庫 ACID；MongoDB 日誌沒有跨庫兩階段提交。
搜尋／查看的日誌寫入失敗會回傳 503，而非宣稱成功；網路回應遺失後重試仍可能多記一次查看。
這些日誌是操作次數，不是 exactly-once 瀏覽量。正式產品若需更強一致性，需另設 outbox／重試設計。

## 2. Transaction & Concurrency Control

### 2.1 MVCC 與交易範圍

所有 Repository 方法均透過 `with pool.connection(), conn.transaction()` 執行；
只有交易提交成功才回傳成功結果，例外會回滾。一般寫入採 PostgreSQL 預設 **READ COMMITTED**。
MVCC 讓讀取看見已提交版本，但不會自動避免「讀舊值再覆寫」的 lost update。
Dashboard／Overview 的多個彙總查詢使用 **REPEATABLE READ READ ONLY**，
讓指標與折線圖使用一致快照。

| 操作 | 機制 | 防止的問題 |
|---|---|---|
| 收藏／取消收藏 | event `FOR SHARE` + `(user_id,event_id)` PK + `ON CONFLICT DO UPDATE` | 事件在寫入期間消失、首次插入競爭、重複收藏列 |
| 更新 Tag | tag `FOR UPDATE` + `expected_updated_at` 比較 + DB 更新時間觸發器 | 同時編輯造成 lost update |
| 場次套用／移除 Tag | 先 stream `FOR UPDATE`，再 tag `FOR SHARE`，檢查頻道 | M:N 競爭、跨頻道套用、鎖取得順序不一致 |
| 建立關鍵字 | 含 NULL 頻道的大小寫不敏感唯一索引，捕捉 `UniqueViolation` | 「先查不存在、再插入」競爭 |
| EventSub Webhook | 通知唯一鍵 + 原子完整事件交易 | Webhook 重送造成重複事件、半套 subtype／使用者資料 |

#### 收藏與冪等 Upsert

```sql
BEGIN;
SELECT event_id FROM event WHERE event_id = $1 FOR SHARE;
INSERT INTO collects (user_id, event_id, status)
VALUES ($2, $1, $3)
ON CONFLICT (user_id, event_id) DO UPDATE
SET status = EXCLUDED.status,
    collected_at = CASE WHEN EXCLUDED.status = 'removed'
                        THEN collects.collected_at ELSE EXCLUDED.collected_at END,
    updated_at = NOW();
COMMIT;
```

上面以 PostgreSQL `$n` 表示參數位置；Python 實作使用 `%s`。
單靠 `SELECT FOR UPDATE` 鎖收藏列無法處理「該列尚不存在」；
唯一鍵與 Upsert 才能涵蓋第一次收藏的競爭。取消收藏保留原收藏時間，重新收藏更新時間。
並行切換的最後狀態由實際序列化順序決定，而不是瀏覽器發出順序；列數始終不超過一列。

#### Tag 的悲觀鎖與樂觀版本

1. `SELECT * FROM tag WHERE tag_id = %s FOR UPDATE`，鎖到交易結束。
2. 驗證頻道所有權，再比較完整時間戳（含微秒）。
3. 不符則拋出 `RepositoryError(409, ...)`；符合則更新，由 `clock_timestamp()` 觸發器產生新版本。
4. 同頻道重名由唯一索引拒絕，也轉成 409。

第二個請求等待第一個提交後，讀到新的 `updated_at`，不能用舊版本覆蓋。
這不是用 Python 全域鎖模擬 DB 鎖，因此不同 backend worker 同樣受到 PostgreSQL 保護。

#### M:N 指派

所有指派／移除均先鎖 stream，再讀鎖 tag。確認兩者均屬於請求頻道後，
`INSERT ... ON CONFLICT DO NOTHING` 或 `DELETE`。同一場次的修改會序列化；
不同場次仍可併行。同頻道複合 FK 是第二道完整性保護。

#### Webhook 原子去重

`webhook_message` 使用 `ON CONFLICT (twitch_message_id) DO NOTHING RETURNING twitch_message_id`。
首位寫入者在同一交易內 Upsert 未知使用者、插入 event、插入正確 subtype。
另外七位等待唯一鍵競爭結束後，在 READ COMMITTED 的下一個 statement 看見已提交的
`event_id`，回傳相同 ID 與 `duplicate: true`。
如果首位的內容不合法，通知鍵、未知使用者與 event 全部回滾，後續有效重送可重新成功。

### 2.2 課堂雙分頁示範

#### 方式一：前端 UI 雙分頁直接示範（推薦）

1. 以真實 DB 模式搭配 `ENABLE_DEV_LOGIN=true`（或已完成 Twitch Broadcaster OAuth 登入）啟動後端與前端 `http://localhost:5173`。
2. 開啟兩個瀏覽器分頁（Tab A 與 Tab B），皆點選側邊欄 **Demo Admin Login（示範管理員登入）** 並進入 **`Stream Management`（場次管理）** 頁面。
3. 在 Tab A 與 Tab B 同時對**同一個自訂 Tag** 點擊 **Edit（編輯）**，使兩邊都載入相同的 `expected_updated_at`。
4. 先在 Tab A 修改名稱並儲存（成功回傳 `200 OK`）；再於尚未重載的 Tab B 修改名稱並儲存 → 後端 `SELECT ... FOR UPDATE` 偵測版本過期，直接回傳 `409 Conflict`，Tab B 隨即顯示樂觀鎖併行衝突警示橫幅與「載入最新重試」按鈕。

#### 方式二：Swagger / DevTools 原生 HTTP 示範

若想在瀏覽器 Console 直接觀察原始 HTTP 狀態碼與 JSON，先以 `ENABLE_DEV_LOGIN=true` 啟動真實 DB 模式 API，在兩個分頁開啟 `http://localhost:8000/docs` 並先登入取得 `tw_session` Cookie：

```javascript
// 先建立示範 Broadcaster/Admin Session Cookie（僅需在其中一個分頁執行一次）
await fetch('/api/auth/mock/login', { method: 'POST' });
```

接著在分頁 A 的 Console 建立示範 Tag：

```javascript
var demo = await (await fetch('/api/tags', {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({broadcaster_id: 'u_shroud', tag_name: '課堂-' + Date.now()})
})).json();
console.log(demo.tag_id);
```

將該 ID 貼到 **兩個分頁**，並在任何更新之前，各自讀取：

```javascript
var id = '貼上同一個 tag_id';
var snapshot = (await (await fetch('/api/tags?broadcaster_id=u_shroud')).json())
  .items.find(t => t.tag_id === id);
var rename = async name => {
  var response = await fetch('/api/tags/' + id, {
    method: 'PUT', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      broadcaster_id: 'u_shroud', tag_name: name, description: '雙分頁示範',
      expected_updated_at: snapshot.updated_at
    })
  });
  console.log(response.status, await response.json());
};
```

在 A 執行 `await rename('分頁-A-' + id)`，再於尚未重載的 B 執行
`await rename('分頁-B-' + id)`：A 得到 200，B 得到 409；重新 GET 後再更新才成功。
順序演示驗證「過期版本不可覆蓋」；真正同時送出的競爭由下方 `tests/concurrency/test_multi_client_concurrency.py` 的 Barrier 多執行緒併行測試證明。
展示後可用 `DELETE /api/tags/{id}?broadcaster_id=u_shroud` 清理示範標籤。

## 3. 真實多客戶端測試結果

`tests/concurrency/test_multi_client_concurrency.py` 使用獨立 `TestClient` HTTP session，
`ThreadPoolExecutor` 搭配 `Barrier` 讓 2–8 位客戶端同時發送。
一個控制 client 管理 lifespan，worker 不各自關閉共享 pool；
API 仍執行真正的同步端點、SQL 交易及 Mongo 操作，不替換 Repository。
測試前確認 PostgreSQL major=16、MongoDB major=7；事後由獨立 PG 連線確認已提交結果。

| 情境 | 同時客戶端 | 實際驗證 |
|---|---:|---|
| 同版本 Tag 更新 | 2 | 恰好 1 個 200、1 個 409；DB 保留勝出者內容 |
| 同場次兩個 Tag attach/detach | 8 | 三輪混合切換全為 200，無 deadlock／500；最後全加=2 列、全移除=0 列 |
| 同一使用者／事件收藏 | 8 | 全為 200，`collects` 恰好 1 列；混合取消／收藏仍僅 1 列 |
| 相同全站關鍵字（含大小寫變體） | 6 | 恰好 1 個 201、5 個 409；資料庫僅 1 列 |
| 同通知 ID 的聊天 Webhook | 8 | 1 個 `duplicate:false`、7 個 `true`；相同 event_id，通知／事件／聊天／新使用者各 1 列 |

額外檢驗：無效 subtype 的完整回滾、可重送同一通知鍵、8 執行緒共享 singleton、
lifespan 關閉與重開、PostgreSQL 故障時仍檢查 MongoDB、搜尋字面 SQL 符號、
種子訊息 ID 回覆解析、全站搜尋即使空頁仍歸入所有命中頻道。

驗證結果（對應目前完整自動化測試套件）：

- `DATA_BACKEND=database`：functional（`131`）+ concurrency（`8`）+ e2e（`8`）共 **147 passed**。
- `DATA_BACKEND=mock`：functional（`131`）+ e2e（`8`）共 **139 passed**。
- `DATA_BACKEND=db` 相容別名：functional + e2e **139 passed**；未設定 `DATA_BACKEND` 時亦確認採 database 且雙庫健康檢查成功。
- `tests/db`：schema／Q1–Q10／Mongo／重複 Seed **87 passed**。

HTTP 測試有既有 Starlette/httpx 相容層的 deprecation warning，不影響通過。
這是應用內 HTTP 傳輸的整合／正確性測試，不是瀏覽器渲染、網路吞吐量或多機壓力測試。

## 4. 120,000 筆資料的 EXPLAIN 實測

### 4.1 可重現方法

- 時間：2026-11-21 08:03 UTC。
- 環境：macOS 15.6.1 ARM64；Docker 中 PostgreSQL **16.16 aarch64 Alpine**、MongoDB 7。
- Seed：`--scale large`，**120,000 events、84,339 message_event**。
- 第一階段只載入 `schema.sql` 與 Seed；保留 PK／UNIQUE 完整性索引，
  **未套用 `indexes.sql`**，不是完全沒有任何索引。
- 每階段先 `ANALYZE`；每一查詢暖機 1 次，再測量 5 次，報告 **Execution Time 中位數**。
- 第二階段套用 `indexes.sql`、`ANALYZE`，以相同 SQL／參數重測，不修改資料。
  不設定 `enable_seqscan=off`，不強迫 planner。
- 測量的是 DB 執行時間，**不含 API、Mongo 寫入、序列化或網路耗時**。
  快取為暖機條件，不代表冷磁碟 I/O；結果受硬體、資料分佈、planner 與 JIT 影響。
- 完整 SQL、參數、五次樣本、代表性完整計畫保存在
  [`performance-plans.json`](performance-plans.json)，由 [`../db/benchmark.py`](../db/benchmark.py) 直接產生。

### 4.2 摘要

加速比 = 索引前中位數 ÷ 索引後中位數。

| 查詢（同參數） | 回傳列 | 索引前 ms | 索引後 ms | 加速比 | 主要計畫變化 |
|---|---:|---:|---:|---:|---|
| `ILIKE '%clutch%'` 聊天子字串 | 11,975 | 44.380 | 7.981 | **5.56×** | Seq Scan → GIN Bitmap Index Scan |
| Shroud、cheer、一天時間範圍 | 79 | 6.547 | 0.095 | **68.92×** | Seq Scan → 複合 B-tree Bitmap Index Scan |
| 從 `ev_msg_4` 找完整對話（含兄弟） | 5 | 84.724 | 0.295 | **287.20×** | 遞迴反覆 Seq Scan → 父節點 Index Scan |

五次 Execution Time（ms）：

| 查詢 | 索引前樣本 | 索引後樣本 |
|---|---|---|
| 子字串 | 43.116, 51.533, 46.182, 44.380, 42.496 | 8.009, 7.981, 8.287, 7.960, 7.782 |
| 頻道事件 | 6.411, 6.547, 6.593, 6.383, 6.701 | 0.109, 0.097, 0.095, 0.083, 0.077 |
| 對話樹 | 83.350, 81.707, 85.669, 84.724, 91.068 | 0.309, 0.295, 0.295, 0.443, 0.256 |

### 4.3 子字串查詢：實際計畫

SQL：`SELECT event_id, message FROM message_event WHERE message ILIKE '%clutch%'`。
這是 API 搜尋的文字篩選核心，不是完整分頁／JOIN 端點的耗時。

索引前：

```text
Seq Scan on message_event  (cost=0.00..2223.24 rows=11927 width=49) (actual time=0.007..44.008 rows=11975 loops=1)
  Filter: (message ~~* '%clutch%'::text)
  Rows Removed by Filter: 72364
  Buffers: shared hit=1169
Planning Time: 0.107 ms
Execution Time: 44.380 ms
```

索引後：

```text
Bitmap Heap Scan on message_event  (cost=117.97..1436.06 rows=11927 width=49) (actual time=1.135..7.620 rows=11975 loops=1)
  Recheck Cond: (message ~~* '%clutch%'::text)
  Heap Blocks: exact=1156
  Buffers: shared hit=1180
  ->  Bitmap Index Scan on idx_message_event_trgm  (cost=0.00..114.99 rows=11927 width=0) (actual time=1.060..1.060 rows=11975 loops=1)
        Index Cond: (message ~~* '%clutch%'::text)
        Buffers: shared hit=24
Planning:
  Buffers: shared hit=1
Planning Time: 0.073 ms
Execution Time: 7.981 ms
```

命中約 14.2% 訊息且分散在多個 heap page，因此 shared buffers 並沒有大幅下降；
加速主要來自 GIN 先縮小需做文字比對的候選集合。不可只看 Buffers 數量推論快慢。

### 4.4 頻道、事件種類與時間範圍

```sql
SELECT event_id, user_id, occurred_at FROM event
WHERE broadcaster_id = 'u_shroud' AND event_type = 'cheer'
  AND occurred_at >= '2026-11-04T00:00:00Z'::timestamptz
  AND occurred_at < '2026-11-05T00:00:00Z'::timestamptz
ORDER BY occurred_at DESC;
```

以下摘錄省略較長的 Filter／Index Cond，完整原文見 JSON。

索引前：

```text
Sort  (cost=4144.81..4144.96 rows=61 width=32) (actual time=6.516..6.519 rows=79 loops=1)
  Sort Key: occurred_at DESC
  Sort Method: quicksort  Memory: 29kB
  Buffers: shared hit=1743
  ->  Seq Scan on event  (cost=0.00..4143.00 rows=61 width=32) (actual time=0.158..6.481 rows=79 loops=1)
        Rows Removed by Filter: 119921
        Buffers: shared hit=1743
Planning Time: 0.070 ms
Execution Time: 6.547 ms
```

索引後：

```text
Sort  (cost=175.55..175.67 rows=48 width=32) (actual time=0.067..0.070 rows=79 loops=1)
  Sort Key: occurred_at DESC
  Sort Method: quicksort  Memory: 29kB
  Buffers: shared hit=79
  ->  Bitmap Heap Scan on event  (cost=5.15..174.21 rows=48 width=32) (actual time=0.021..0.053 rows=79 loops=1)
        Heap Blocks: exact=75
        Buffers: shared hit=79
        ->  Bitmap Index Scan on idx_event_broadcaster_type_occurred  (cost=0.00..5.14 rows=48 width=0) (actual time=0.013..0.013 rows=79 loops=1)
              Buffers: shared hit=4
Planning Time: 0.061 ms
Execution Time: 0.095 ms
```

複合索引利用兩個等值條件與時間範圍縮小到 79 筆。Planner 選擇 Bitmap Heap Scan 後仍有排序，
不是所有 B-tree 計畫都直接消除 `ORDER BY`。

### 4.5 WITH RECURSIVE 對話樹

使用 Repository 的同一份 `THREAD_SQL`，參數 `("ev_msg_4", "u_viewer1")`，
包含向上追溯、向下展開、使用者名稱、收藏與 `has_thread`。

索引前的向下展開分支（摘錄）：

```text
    ->  Recursive Union  (cost=0.42..23302.08 rows=101 width=49) (actual time=0.014..43.315 rows=5 loops=1)
          Buffers: shared hit=4680
                ->  Seq Scan on message_event child  (cost=0.00..2012.39 rows=84339 width=26) (actual time=0.006..4.171 rows=84339 loops=4)
                      Buffers: shared hit=4676
Execution Time: 84.724 ms
```

索引後同一分支：

```text
    ->  Recursive Union  (cost=0.42..844.72 rows=101 width=49) (actual time=0.010..0.027 rows=5 loops=1)
          Buffers: shared hit=17
                ->  Index Scan using idx_message_reply_to on message_event child  (cost=0.29..8.32 rows=1 width=26) (actual time=0.002..0.002 rows=1 loops=5)
                      Buffers: shared hit=13
Execution Time: 0.295 ms
```

向上找父節點本來即可使用主鍵；新增 `reply_to_event_id` 部分索引主要改善反向找子節點。
整體執行 shared hits 從 **5,910 → 81**。索引前計畫另觸發預設 JIT，
代表樣本的 JIT Total 為 **28.292 ms**，索引後因估計成本降低而未觸發；
因此 287.20× 是「自然 planner 完整執行」的實測差異，不能全歸因於掃描次數，
也不能外推成任意大型對話串都有同樣倍率。

## 5. 重現與清理

在專案根目錄執行；下列帳密僅用於本機拋棄式測試容器。
請先確定同名容器與連接埠未被其他工作使用；不要刪除或覆寫他人的資料庫。根目錄 `pytest.ini` 已設定 `pythonpath = . backend`，因此無須手動設定 `PYTHONPATH`。

### 🍎 macOS / 🐧 Linux（`zsh` / `bash`）

```bash
docker run -d --name tw_be_db_pg \
  -e POSTGRES_USER=twitch -e POSTGRES_PASSWORD=twitch_pw -e POSTGRES_DB=twitch_witch \
  -p 55432:5432 postgres:16-alpine
docker run -d --name tw_be_db_mongo -p 57017:27017 mongo:7

# 等服務準備完成；必要時重試這兩個 readiness 指令。
docker exec tw_be_db_pg pg_isready -U twitch -d twitch_witch
docker exec tw_be_db_mongo mongosh --quiet --eval 'db.adminCommand({ping: 1}).ok'

export DATABASE_URL=postgresql://twitch:twitch_pw@localhost:55432/twitch_witch
export MONGO_URL=mongodb://localhost:57017
export MONGO_DB=twitch_witch

.venv/bin/python db/seed.py --pg-url "$DATABASE_URL" --mongo-url "$MONGO_URL" \
  --scale large --init-schema
.venv/bin/python db/benchmark.py --pg-url "$DATABASE_URL" \
  --output docs/performance-plans.json
```

`benchmark.py` 會確認至少 120,000 筆且尚未套用待比較索引，再自動完成前測、套索引、後測。
輸出檔為刻意保存的量測證據，不含連線字串／密碼。執行時會覆寫該次結果，故報告數值須同步更新。

接著僅在上述**本次建立的拋棄式容器**清除 benchmark 資料，重新建立小型 Seed 並執行測試：

```bash
docker exec tw_be_db_pg psql -U twitch -d twitch_witch -v ON_ERROR_STOP=1 \
  -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
docker exec tw_be_db_mongo mongosh --quiet twitch_witch --eval 'db.dropDatabase().ok'
.venv/bin/python db/seed.py --pg-url "$DATABASE_URL" --mongo-url "$MONGO_URL" \
  --scale small --init-schema --apply-indexes

DATA_BACKEND=database PG_CONTAINER=tw_be_db_pg MONGO_CONTAINER=tw_be_db_mongo \
  .venv/bin/python -m pytest tests/functional tests/concurrency tests/e2e -v
TW_TEST_PG_URL="$DATABASE_URL" TW_TEST_MONGO_URL="$MONGO_URL" TW_TEST_MONGO_DB="$MONGO_DB" \
  .venv/bin/python -m pytest tests/db -v
DATA_BACKEND=mock .venv/bin/python -m pytest tests/functional tests/e2e -q

docker rm -f tw_be_db_pg tw_be_db_mongo
```

### 🪟 Windows（`PowerShell` — 免執行 `Activate.ps1`）

```powershell
docker run -d --name tw_be_db_pg -e POSTGRES_USER=twitch -e POSTGRES_PASSWORD=twitch_pw -e POSTGRES_DB=twitch_witch -p 55432:5432 postgres:16-alpine
docker run -d --name tw_be_db_mongo -p 57017:27017 mongo:7

docker exec tw_be_db_pg pg_isready -U twitch -d twitch_witch
docker exec tw_be_db_mongo mongosh --quiet --eval "db.adminCommand({ping: 1}).ok"

$env:DATABASE_URL="postgresql://twitch:twitch_pw@localhost:55432/twitch_witch"
$env:MONGO_URL="mongodb://localhost:57017"
$env:MONGO_DB="twitch_witch"

# (若需透過 mongo_init.js 手動初始化，PowerShell 請改用管線取代 `<` 重導向：
#  Get-Content -Raw -Encoding UTF8 db/mongo_init.js | docker exec -i tw_be_db_mongo mongosh --quiet twitch_witch
#  或直接由下方 seed.py 自動初始化 MongoDB)
.venv\Scripts\python db/seed.py --pg-url $env:DATABASE_URL --mongo-url $env:MONGO_URL --scale large --init-schema
.venv\Scripts\python db/benchmark.py --pg-url $env:DATABASE_URL --output docs/performance-plans.json

# 重建小型 Seed 並執行完整測試後清理容器
docker exec tw_be_db_pg psql -U twitch -d twitch_witch -v ON_ERROR_STOP=1 -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
docker exec tw_be_db_mongo mongosh --quiet twitch_witch --eval "db.dropDatabase().ok"
.venv\Scripts\python db/seed.py --pg-url $env:DATABASE_URL --mongo-url $env:MONGO_URL --scale small --init-schema --apply-indexes

$env:DATA_BACKEND="database"; $env:PG_CONTAINER="tw_be_db_pg"; $env:MONGO_CONTAINER="tw_be_db_mongo"
.venv\Scripts\python -m pytest tests/functional tests/concurrency tests/e2e -v
$env:TW_TEST_PG_URL=$env:DATABASE_URL; $env:TW_TEST_MONGO_URL=$env:MONGO_URL; $env:TW_TEST_MONGO_DB=$env:MONGO_DB
.venv\Scripts\python -m pytest tests/db -v
$env:DATA_BACKEND="mock"
.venv\Scripts\python -m pytest tests/functional tests/e2e -q

Remove-Item Env:DATABASE_URL, Env:MONGO_URL, Env:MONGO_DB, Env:DATA_BACKEND, Env:PG_CONTAINER, Env:MONGO_CONTAINER, Env:TW_TEST_PG_URL, Env:TW_TEST_MONGO_URL, Env:TW_TEST_MONGO_DB
docker rm -f tw_be_db_pg tw_be_db_mongo
```

測試結束後必須執行最後一行；中途失敗也應清理自己建立的容器。這些功能測試會產生永久事件，
只適用專用測試庫。`--init-schema` 僅接受空 schema，Seed 不會替使用者清空既有資料。

本次量測與測試後已移除兩個驗證容器；應用程式碼、測試、實際計畫及報告保存在分支中。

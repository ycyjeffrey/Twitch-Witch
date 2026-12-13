# 交易、併行控制與查詢效能

## 1. 儲存與交易邊界

FastAPI 的 DatabaseRepository 透過 psycopg pool 存取 PostgreSQL，以 MongoClient 保存搜尋／點閱紀錄與追隨快照。每個請求使用獨立連線／交易，程序結束時關閉 clients；多 worker 各有自己的 pool，總連線數須合併計算。

一般交易為 `READ COMMITTED`；Dashboard／Overview 使用 `REPEATABLE READ READ ONLY`，讓多個彙總查詢讀取一致快照。PostgreSQL 核心寫入是單庫 ACID，MongoDB 日誌與快照沒有跨庫兩階段提交。

非空白訊息搜尋與成功展開對話會寫 MongoDB 日誌，寫入失敗回報錯誤。每日追隨同步流程見 [backend.md](backend.md#追隨者同步)。

## 2. 交易與併行控制

| 操作 | 保護方式 | 目的 |
|---|---|---|
| 收藏／取消 | event `FOR SHARE`、複合主鍵、`ON CONFLICT DO UPDATE` | 防止重複列，涵蓋第一次收藏競爭 |
| 編輯 Tag | `FOR UPDATE`＋`expected_updated_at` | 拒絕舊版本覆蓋，回傳 `409` |
| 套用／移除 Tag | 先鎖 stream，再讀鎖 tag；同頻道複合外鍵 | 統一鎖順序與防止跨頻道套用 |
| 建立關鍵字 | 含 NULL 頻道／大小寫規則的唯一索引 | 同時建立相同追蹤時僅一筆成功 |
| EventSub | 通知唯一鍵＋父事件／subtype 同一交易 | 防重送、避免半套事件；無效事件完整回滾 |
| 每日追隨同步 | 頻道 advisory lock、差異唯一鍵、版本化快照 | 防同頻道併行同步與重試重複寫入 |

首次收藏尚無資料列，由唯一鍵與 UPSERT 處理競爭。取消保留原收藏時間，重新收藏更新時間；最後狀態依資料庫的序列化順序決定。

Tag 第二個更新請求等候第一個提交後，會讀到新 `updated_at`，因版本不同而拒絕覆寫；同頻道重名也可能回 `409`，須按錯誤內容區分。

### 兩個分頁編輯同一個標籤

1. 依 [README](../README.md) 啟動 Full DB 示範登入或後端 Mock。
2. 兩個瀏覽器分頁都進入 Stream Management，對同一 Tag 按 Edit。
3. 分頁 A 修改並儲存；分頁 B 不重新載入，直接送出舊版本。
4. A 應成功，B 應得到版本衝突，載入最新內容後才能重試。

`tests/concurrency/` 另用 Barrier 與 ThreadPoolExecutor 對齊 2–8 個 client 的請求；設定見 [testing.md](testing.md)。

## 3. 測試範圍

既有併行測試涵蓋同版本 Tag 更新、套用／移除標籤、同一事件收藏、重複關鍵字與通知去重，並由資料庫核對提交後結果。功能及資料庫測試另涵蓋 rollback、約束、角色與查詢結果。

測試案例與指令見 [testing.md](testing.md)。本次執行的是下節查詢量測。

## 4. SQL 查詢效能與索引分析

### 4.1 索引配置與方法

2026-12-12 的資料庫副本共有 **37 個索引**：17 個主鍵、8 個其他唯一、12 個非唯一。實驗依執行計畫選擇非唯一索引，每次只移除一個，其餘保持不變。

本節選擇系統三項既有操作，關注四個索引：

| 索引 | 欄位／種類 | 用途 |
|---|---|---|
| `idx_message_event_trgm` | `message`，GIN trigram | 訊息子字串搜尋 |
| `idx_event_broadcaster_type_occurred` | `(broadcaster_id, event_type, occurred_at DESC)` | 頻道、事件類型與時間篩選 |
| `idx_event_user_occurred` | `(user_id, occurred_at DESC)` | 使用者事件／追隨歷史 |
| `idx_message_reply_to` | `reply_to_event_id`，非 NULL 部分索引 | 由父訊息查子回覆 |

資料為 **120,000 筆合成事件、88,342 筆訊息**，程式版本為 `2cc9bea`，PostgreSQL 16.16。每個條件先暖機兩次、測十次，以 `EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON)` 取得時間與計畫，報告中位數。

實測使用完整 Repository SQL；下文只節錄主要條件。時間為各 SELECT 的 `Execution Time` 加總，量測範圍限於資料庫執行。使用者／頻道檢查包含在內，移除前後結果一致，測完恢復副本索引。

### 4.2 訊息關鍵字搜尋

訊息搜尋提供頻道、發言者、收藏與對話旗標，並計算完整命中數。本次由 `u_viewer1` 搜尋 `clutch`，其餘篩選留空，共命中 **12,614 筆**，首頁回傳 30 筆。

原 SQL JOIN 訊息、事件、使用者與收藏，以 `matched AS MATERIALIZED` 共用命中集合，再按時間／ID 排序分頁，並回傳總數。核心條件為：

```sql
WHERE m.message ILIKE '%clutch%'
```

為支援任意位置的子字串搜尋，系統建立：

```sql
CREATE INDEX idx_message_event_trgm
ON message_event USING GIN (message gin_trgm_ops);
```

| 條件 | 中位數（ms） |
|---|---:|
| 保留全部索引 | 74.021 |
| 只移除訊息文字 GIN | 115.325 |

有索引時為 Bitmap Index Scan／Bitmap Heap Scan，移除後改為 Seq Scan，完整操作時間比約 **1.56 倍**。

### 4.3 頻道事件搜尋與統計

主播需依事件類型與日期查詢頻道互動。本次以 `u_shroud` 查自己頻道 **2026-11-04 至 11-05（UTC，包含尾日）**的 cheer，共 **75 筆**，首頁回傳 30 筆。

```sql
WHERE e.broadcaster_id = 'u_shroud'
  AND e.event_type = 'cheer'
  AND e.occurred_at >= '2026-11-04T00:00:00Z'
  AND e.occurred_at <= '2026-11-05T23:59:59.999999Z'
```

完整 SQL 還 JOIN 事件子表、使用者與本人收藏，計算完整總數／數量統計，並取得命中觀眾的追隨歷史。事件摘要採共用 SQL，亦檢查子回覆是否存在。計畫實際使用的三個索引分別負責：

- **頻道／類型／時間**：縮小主要事件候選範圍。
- **使用者／時間**：查詢相關觀眾的追隨歷史。
- **回覆**：檢查共用摘要的子回覆。

| 只移除的索引 | 保留時（ms） | 移除後（ms） | 移除／保留 |
|---|---:|---:|---:|
| `idx_event_broadcaster_type_occurred` | 22.202 | 27.879 | 1.26 倍 |
| `idx_event_user_occurred` | 22.202 | 37.052 | 1.67 倍 |
| `idx_message_reply_to` | 22.202 | 237.768 | 10.71 倍 |

第一個索引對應兩個等值條件與一個時間範圍；移除後改用較一般的 `idx_event_broadcaster_occurred`，因此仍有替代路徑。回覆索引移除後則有重複掃描訊息表的成本，影響較大。

本次回覆檢查的索引影響較大，顯示共用摘要也是完整事件查詢的成本來源。

### 4.4 展開完整對話

View Thread 需要顯示根訊息與所有回覆分支。本次由 `u_viewer1` 查看 `ev_msg_4`，以遞迴 SQL 向上找根、向下展開，再 JOIN 名稱與收藏並排序，共回傳相同 **5 個節點**。

向下展開的關鍵是：

```sql
FROM tree
JOIN message_event child
  ON child.reply_to_event_id = tree.event_id
```

事件 ID 主鍵用於定位訊息；向下展開使用父訊息欄位的索引：

```sql
CREATE INDEX idx_message_reply_to
ON message_event (reply_to_event_id)
WHERE reply_to_event_id IS NOT NULL;
```

| 條件 | 中位數（ms） |
|---|---:|
| 保留全部索引 | 0.4795 |
| 只移除回覆索引 | 66.1925 |

時間比約 **138.04 倍**。回覆索引減少遞迴的重複掃描；移除後的代表計畫另有約 25.653 ms 的 JIT 成本，兩者共同影響執行時間。

### 4.5 結果整理與限制

![三項既有功能的單一索引移除對照](performance-index-comparison.svg)

三項指定查詢均觀察到索引收益。圖表各面板使用獨立尺度；原 SQL／參數、樣本及計畫摘要見 [performance-plans.json](performance-plans.json)。

## 5. 重現方式

1. 使用相同版本、固定日期的 `large` 種子資料，核對筆數與 37 個索引；準備方式見 [README](../README.md) 與 [database-sql.md](database-sql.md#6-種子資料)。
2. 建立隔離資料庫副本，索引操作只在副本執行。
3. 依 [原始證據](performance-plans.json) 的各組 `statements`／`params`／`parameter_types` 執行原 SELECT。訊息案例取 30 筆首頁，事件案例使用文件中的 UTC 邊界，對話使用固定 seed ID。
4. 保留全部索引，暖機兩次、量測十次；同輪各 SELECT 的 Execution Time 加總。
5. 依 `used_nonunique_indexes` 每次只選一個，以 `BEGIN → DROP INDEX → 相同暖機／量測 → ROLLBACK` 暫時移除。索引名稱與定義見證據；確認在副本並保留連線，測完或失敗均先 ROLLBACK，不 COMMIT 刪除。
6. 核對結果、排序／總數一致與索引已恢復，保存每次樣本。

本次使用副本持久移除／重建索引，最後恢復原狀；交易方式適合手動重現。每條 SQL timeout 15 秒、鎖等待 2 秒。原庫與副本最後均維持 37 個索引，事件／訊息仍為 120,000／88,342 筆。

[benchmark.py](../db/benchmark.py) 使用早期整組索引比較方法。重現本節應使用目前 JSON 的查詢與單一索引條件；另存輸出，保留現有實測結果。

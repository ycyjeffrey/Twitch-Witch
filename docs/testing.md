# 自動化測試架構與執行指南 (`tests/`)

本專案建立四層完整的 `pytest` 自動化測試套件，涵蓋 API 功能、資料庫完整性約束與 10 組核心查詢、雙前端併行交易控制，以及前後端整合契約驗證。

---

## 1. 測試目錄總覽

| 測試套件 | 路徑 | 測試重點 | 測試數量 |
|---|---|---|---|
| **API 功能測試** | `tests/functional/` | 驗證所有 REST 端點：Dashboard、多條件訊息搜尋、`WITH RECURSIVE` 對話樹、事件發起者篩選與統計、匿名遮罩、收藏軟刪除、關鍵字追蹤、場次與自訂 Tag、EventSub Webhook 去重與 Simulator | 75 項 |
| **資料庫與核心查詢測試** | `tests/db/` | 驗證 PostgreSQL 16 共 15 張正規化資料表、子類別與匿名規則 Trigger、跨頻道複合外鍵約束、父訊息刪除 `ON DELETE SET NULL`，以及報告 10 組核心 SQL／MongoDB 查詢（Q1–Q10） | 88 項 |
| **多客戶端併行控制測試** | `tests/concurrency/` | 以 `ThreadPoolExecutor` 模擬 2～8 個前端視窗同時發送請求，驗證 `SELECT ... FOR UPDATE` Row Lock、Tag 樂觀鎖 `409 Conflict`、收藏與關鍵字原子 Upsert／唯一約束、Webhook 高併發冪等去重 | 8 項 |
| **前後端連通 E2E 測試** | `tests/e2e/` | 驗證 Vite 前端 (`localhost:5173`) CORS 預檢請求、預設 HTTP 模式設定、深色日期區間選擇器、事件發起者與場次 Tag 篩選、Broadcaster／Viewer 角色導覽邊界，以及完整 7 大頁面連續操作工作流 | 7 項 |

---

## 2. 一鍵執行全套測試（建議流程）

```bash
# 1. 啟動雙資料庫容器 (PostgreSQL 16 + MongoDB 7)
docker compose up -d

# 2. 建立虛擬環境並安裝依賴
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# 3. 匯入種子資料 (small 約 1,500 筆秒級完成；medium 約 25,000 筆；large 約 120,000 筆)
.venv/bin/python db/seed.py --scale medium

# 4. 一次跑完四大測試套件 (共 178 項測試)
PYTHONPATH=backend .venv/bin/pytest tests/ -v
```

---

## 3. 無資料庫快速驗證（Mock 模式）

若在尚未啟動 Docker 的環境下想單獨測試後端路由與前端契約：

```bash
DATA_BACKEND=mock PYTHONPATH=backend .venv/bin/pytest tests/functional tests/e2e -v
```

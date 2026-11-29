# Twitch Witch 前端架構說明 (`frontend/`)

本前端採用 **Vue 3 + Vite + Tailwind CSS v4 + Chart.js (`vue-chartjs`)** 實作，嚴格遵循 **Client-Server 分離架構**（獨立運行於 `http://localhost:5173`，透過 REST JSON API 存取後端 `http://localhost:8000/api`）。

---

## 1. 給習慣 HTML + CSS + JS 組員的 3 分鐘上手指南

每個 `.vue` 單檔元件（Single-File Component, SFC）其實就是把傳統三個區塊合在同一個檔案：
1. `<script setup>`：一般 JavaScript 變數與 `async function`（用 `ref(...)` 包住的變數改變時，畫面會自動更新，不用手動寫 `document.getElementById`）。
2. `<template>`：標準 HTML 標籤，搭配 `@click="函式"` 綁定按鈕、`v-for` 跑迴圈渲染卡片、`v-model` 雙向綁定輸入框。
3. **Tailwind CSS Class**：直接在 `class="..."` 寫樣式（例如 `bg-[#1C1C24] rounded-2xl p-6`），對齊 Figma 深色電競紫設計稿（主色 `#9146FF`）。

---

## 2. 目錄結構與 Figma 畫面對應

```text
frontend/src/
├── main.js                         # 程式入口
├── style.css                       # Tailwind v4 入口、深色 color-scheme 與日期選擇器跨瀏覽器修復
├── App.vue                         # 左側導覽列 + 右側動態主畫面 + 全局通知 Toast
├── composables/
│   ├── useSession.js               # 共用狀態（角色切換、當前頻道／使用者、頁面搜尋草稿保留、跨分頁 Sync）
│   ├── useSearchPagination.js      # 通用搜尋分頁、競態防護與錯誤重試狀態管理
│   └── useCollectionActions.js     # 書籤收藏／取消收藏同步工具（同步更新清單與對話樹節點）
├── api/
│   ├── index.js                    # 統一 API 呼叫介面（支援 mock / http 無縫切換）
│   └── mockData.js                 # 前端獨立開發與展示用互動式假資料
├── components/
│   ├── SidebarNav.vue              # 側邊欄導覽 + 角色切換器 + EventSub 即時事件模擬器
│   ├── StatCard.vue                # KPI 統計卡片（含漲跌幅百分比）
│   ├── EventBadge.vue              # 事件類型標籤（Follow / Sub / Bits / Gift Subs / Reply）
│   ├── DateFilterInput.vue         # 深色主題日期篩選元件（支援原生鍵盤區段輸入、行事曆彈窗觸發與一鍵清除）
│   ├── SearchPagination.vue        # 分頁導覽列與錯誤重試提示元件
│   ├── ThreadModal.vue             # 對話樹彈窗（視覺化 WITH RECURSIVE 多層縮排對話串）
│   └── FollowerChangesDrawer.vue   # 追隨者新增／退追差異右側抽屜
└── views/
    ├── DashboardView.vue           # [Figma P.10] 頻道總覽、事件趨勢折線圖、最新事件動態
    ├── MessageSearchView.vue       # [Figma P.11-12] 聊天室關鍵字多條件搜尋、展開對話樹、收藏
    ├── EventSearchView.vue         # [Figma P.13] 頻道／個人事件查詢（Broadcaster 依事件發起者篩選、Viewer 依頻道篩選）與右側 5 大累積統計（已依助教回饋移除刪除鈕）
    ├── CollectionsView.vue         # [Figma P.14] 個人書籤收藏夾（依類型分頁篩選、排序、軟移除）
    ├── KeywordTrackingView.vue     # [Figma P.15] 關鍵字追蹤管理（新增、命中數統計、暫停／恢復、一鍵跳轉搜尋）
    ├── AnalyticsView.vue           # [Figma P.16-18 + 助教建議延伸]
    │                               #   - 分頁 1 (Channel Overview)：追隨趨勢、小奇點長條圖、訂閱階層分佈、追隨變動抽屜
    │                               #   - 分頁 2 (Interaction Lab)：場次 Tag 互動流速比較、單場 15 分鐘高光時間軸、核心互動觀眾榜、MongoDB 熱搜詞與熱門對話樹排行
    └── StreamManagementView.vue    # [補齊 Figma P.19] 直播場次建立／結束、頻道自訂 Tag 建立、場次與 Tag 多對多標記，以及依標籤直接篩選實況場次資訊
```

---

## 3. Mock 模式與真實後端連線切換

`src/api/index.js` 透過環境變數 `VITE_API_MODE` 控制資料來源：
- **獨立前端展示模式（`feat/frontend` 預設）**：`VITE_API_MODE=mock`（使用記憶體狀態，點擊收藏、新增 Tag 或右側 EventSub Simulator 皆可即時互動）。
- **串接真實 FastAPI 後端（整合分支預設）**：`VITE_API_MODE=http` 且 `VITE_API_BASE_URL=http://localhost:8000/api`。
- **雙開前端併行展示技巧**：開啟兩個瀏覽器分頁連向 `http://localhost:5173`，在分頁 A 點擊側邊欄下方 `+ Chat Msg` / `+ 300 Bits` 或標記場次 Tag，於分頁 B 點擊 `Sync` 即可驗證伺服器端狀態同步與併行控制。

---

## 4. 啟動與建置指令

```bash
cd frontend
npm install

# 啟動開發伺服器 (http://localhost:5173)
npm run dev

# 執行正式版編譯檢查
npm run build
```

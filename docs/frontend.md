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
│   ├── useSession.js               # 共用狀態（Twitch OAuth 登入狀態、角色選單邊界與自動跳轉、當前頻道／使用者、頁面搜尋草稿保留、跨分頁 Sync）
│   ├── useI18n.js                  # 零依賴 Vue 3 雙語切換（en / zh-TW，持久化於 localStorage['tw_locale'] 並同步 html lang）
│   ├── useSearchPagination.js      # 通用搜尋分頁、競態防護與錯誤重試狀態管理
│   └── useCollectionActions.js     # 書籤收藏／取消收藏同步工具（同步更新清單與對話樹節點）
├── i18n/
│   ├── en.js                       # 英文介面語系字典（424 組鍵值）
│   └── zhTW.js                     # 繁體中文介面語系字典（424 組鍵值，與 en.js 100% 完整對應）
├── utils/
│   └── time.js                     # 統一 UTC+8（Asia/Taipei）日期時間格式化工具（供所有頁面與對話樹共用）
├── api/
│   ├── index.js                    # 統一 API 呼叫介面（支援 mock / http 無縫切換）
│   └── mockData.js                 # 前端獨立開發與展示用互動式假資料
├── components/
│   ├── SidebarNav.vue              # 頂部品牌列含醒目中／英雙語切換鈕（Globe + 中文/EN）+ 依三層權限（Guest / User / Broadcaster）與 Admin 過濾之側邊欄導覽 + 唯讀帳號身分卡 + 角色視角切換器 + 底部 Twitch OAuth／EventSub 控制區塊
│   ├── StatCard.vue                # KPI 統計卡片（含漲跌幅百分比）
│   ├── EventBadge.vue              # 事件類型標籤（Follow / Sub / Bits / Gift Subs / Reply）
│   ├── DateFilterInput.vue         # 深色主題日期篩選元件（支援原生鍵盤區段輸入、行事曆彈窗觸發與一鍵清除）
│   ├── SearchPagination.vue        # 上下雙端同步分頁導覽列與錯誤重試提示元件（支援 position="top" | "bottom"）
│   ├── UserLookupInput.vue         # 隱私優先之使用者自動完成搜尋輸入框（250ms 防抖、支援中英文 login／display_name、圓形頭貼與 Display Name (@login) 清單，取代暴露完整名單之 <select>）
│   ├── ThreadModal.vue             # 對話樹彈窗（視覺化 WITH RECURSIVE 多層縮排對話串；已登入 Viewer 角色顯示書籤收藏鈕）
│   ├── FollowerChangesDrawer.vue   # 追隨者新增／退追差異右側抽屜（讀取每日同步產生之 follower_daily_change；退追／unfollow 資訊統一於此呈現，不列入即時事件篩選器）
│   └── MockEventDrawer.vue         # Mock 模式專屬浮動事件模擬器抽屜（僅於 DATA_BACKEND=mock 或 VITE_API_MODE=mock 時顯示，供助教測試即時注入模擬 EventSub 事件）
└── views/
    ├── DashboardView.vue           # [Broadcaster 專屬 | Figma P.10] 本人頻道總覽、依事件類型切換之每日趨勢折線圖（涵蓋 6 類即時事件，不含 unfollow）、最新事件動態
    ├── MessageSearchView.vue       # [三層共用 | Figma P.11-12] Guest 唯讀查詢（無書籤）；已登入 Viewer 支援跨頻道查詢與書籤收藏；Broadcaster 鎖定自身頻道查詢訊息與對話樹；Broadcaster／Chatter 採用 UserLookupInput 搜尋，結果區提供手動 Refresh 按鈕、上下雙端分頁列與 UTC+8 時間顯示
    ├── EventSearchView.vue         # [需登入 | Figma P.13] Guest 無法存取；已登入 User 嚴格限定查詢本人發起事件與書籤收藏；Broadcaster 嚴格限定查詢自身頻道事件與統計；事件類型篩選僅包含即時事件（不含 unfollow，退追紀錄見 Analytics 的 FollowerChangesDrawer）；Broadcaster／Event Initiator 採用 UserLookupInput 搜尋，結果區提供手動 Refresh 按鈕、上下雙端分頁列與 UTC+8 時間顯示
    ├── CollectionsView.vue         # [已登入 Viewer 專屬 | Figma P.14] 本人書籤收藏夾（依類型分頁篩選、排序、軟移除）
    ├── KeywordTrackingView.vue     # [已登入 Viewer 專屬 | Figma P.15] 本人關鍵字追蹤管理（新增、命中數統計、暫停／恢復、一鍵跳轉搜尋）
    ├── AnalyticsView.vue           # [Broadcaster 專屬 | Figma P.16-18 + 助教建議延伸] 嚴格限定本人頻道（Admin 唯讀檢視模式可切換任意已授權頻道）
    │                               #   - 分頁 1 (Channel Overview)：追隨趨勢、小奇點長條圖、訂閱階層分佈、追隨變動抽屜（FollowerChangesDrawer 顯示每日新增／退追明細）
    │                               #   - 分頁 2 (Interaction Lab)：場次 Tag 互動流速比較、單場 15 分鐘高光時間軸、核心互動觀眾榜，以及透過 `GET /api/analytics/behavior-insights` 渲染之 NoSQL 行為洞察卡片：**Trending Searches**（`search_logs`）與 **Hot Threads**（`thread_view_logs`）
    ├── StreamManagementView.vue    # [Broadcaster 專屬 | 補齊 Figma P.19] 嚴格限定本人頻道，檢視由 Twitch EventSub（stream.online／channel.update／stream.offline）自動同步之直播場次（已移除手動 Start Stream Session／End Stream 控制項），並管理頻道自訂 Tag（新增／行內編輯／刪除，編輯表單送出 `expected_updated_at` 樂觀鎖版本戳，遇 `409 Conflict` 時顯示衝突警示橫幅並提供重新載入最新資料後重試）、場次與 Tag 多對多標記及依標籤篩選場次；Admin 檢視他人頻道時自動切換唯讀模式並隱藏寫入控制項
    └── AdminOverviewView.vue       # [Admin 專屬] 僅於 `is_admin = true` 時顯示；呈現全站已授權實況主目錄、OAuth Token 健康狀態（Active / Missing / Needs Re-auth / Revoked）、缺漏 Scopes、事件／場次統計、手動觸發每日追隨者同步（Sync Followers，支援全站或單一實況主呼叫 POST /api/admin/sync-followers），以及一鍵 Inspect Channel 進入實況主 5 大分頁唯讀檢視（搭配 App.vue 頂部 Admin Inspection Banner 快速切換頻道）
```

### 2.1 三層權限控管、嚴格身分隔離與權限邊界（Guest / User / Broadcaster）

在正式環境／`DATA_BACKEND=database`（且預設 `ENABLE_DEV_LOGIN=false`）模式下，前端已完全隱藏 **EventSub 模擬器**與示範登入按鈕，側邊欄底部由三層權限認證與完整 OAuth 撤銷區塊組成：
- **Demo Admin Login（示範管理員登入）**：只要 `state.devLoginEnabled` 為 `true`（即後端為 `DATA_BACKEND=mock` 或明確設定 `ENABLE_DEV_LOGIN=true`），側邊欄即會顯示此按鈕，方便助教於 Mock 模式或 Full DB 模式下無須 Twitch OAuth 即可測試全站流程與雙分頁併行控制。
- **Event Simulator 浮動抽屜（`MockEventDrawer.vue`）**：**嚴格依據 `state.mockMode`** 顯示（僅限 `DATA_BACKEND=mock` 或 `VITE_API_MODE=mock`），不會僅因 `ENABLE_DEV_LOGIN=true` 而於真實資料庫模式啟用。

同時 `SidebarNav.vue` **已全面移除「Active Channel」與「Viewing As / Logged-in User」身分切換／冒用下拉選單**，目前操作的帳號與頻道身分嚴格由登入之 Twitch 帳號（`tw_session` Cookie）決定。`useSession.js` 定義 `GUEST_PAGES`、`ROLE_PAGES`、`isRoleAllowed()`、`isPageAllowed()` 與 `resolvePageForRole()`，於側邊欄選單（`SidebarNav.vue`）、程式化導覽（`navigate()`）與主畫面渲染（`App.vue`）強制執行三層權限邊界（沿用 `users.is_broadcaster` 欄位、零資料庫 Schema 變動）：

- **Tier 1 — 未登入訪客（Guest，預設狀態）**：
  - 僅顯示且僅可存取 `GUEST_PAGES`（**僅 `Message Search`**），預設首頁為 `Message Search`。
  - 隱藏且鎖定 `Event Search`、`Collections`、`Keyword Tracking`、搜尋／對話樹書籤收藏按鈕、所有實況主頁面（`Dashboard`、`Analytics`、`Stream Management`）與角色切換器。
  - 側邊欄底部顯示附帶 Twitch Glitch 圖示的 **Login with Twitch** 按鈕。
- **Tier 2 — 一般登入使用者（User，`authenticated = true` 且 `is_broadcaster = false`）**：
  - 點擊 **Login with Twitch**（`GET /api/auth/twitch/login`，不請求 EventSub 權限）登入後，以唯讀身分卡顯示 `Signed in as @<user_login>`，嚴格綁定本人 `user_id`，立即解鎖 **`Event Search`**（僅本人發起事件）、**`Collections`**、**`Keyword Tracking`** 與搜尋／對話樹書籤收藏功能。
  - 實況主專屬頁面與 `Broadcaster`／`Viewer (User)` 角色切換器仍保持鎖定；側邊欄底部顯示個人資訊卡片、**Authorize Broadcaster**、**Revoke All & Disconnect**、**Logout** 按鈕與 **Manage on Twitch ↗** 連結。
- **Tier 3 — 已授權實況主（Broadcaster，`authenticated = true` 且 `is_broadcaster = true`）**：
  - 點擊 **Authorize Broadcaster**（`GET /api/auth/twitch/authorize-broadcaster`，附帶 `force_verify=true`）完成授權後，將 `users.is_broadcaster` 設為 `TRUE`，於 HTTPS 環境自動註冊 9 類 EventSub Webhook（含自動同步直播場次的 `stream.online`、`stream.offline`、`channel.update`），並立即解鎖 `Broadcaster`／`Viewer (User)` 角色切換器與主播專屬頁面（**`Dashboard`**、**`Analytics`**、**`Stream Management`**，其中 `StreamManagementView.vue` 僅檢視 EventSub 自動同步之直播場次並管理自訂 Tag，不提供手動 **Start Stream Session** 或 **End Stream** 控制項），且後續重新登入會保留 `is_broadcaster = TRUE` 無須重複授權。
  - **Broadcaster 視角（預設首頁：`Dashboard`）**：唯讀顯示 `Your Channel: <user_name>`（不可切換其他頻道），顯示 `Dashboard`、`Message Search`（鎖定本人頻道）、`Event Search`（本人頻道事件與發起者篩選；選項僅含本人頻道非聊天事件的已知發起者，匿名事件不列入，無事件時為空；若實況主本人曾發起事件亦會列入）、`Analytics`（本人頻道與本人場次時間軸）、`Stream Management`，並提供 **Sync EventSub**（`POST /api/auth/eventsub/sync`）、**Revoke Broadcaster**、**Revoke All & Disconnect** 與 **Logout** 按鈕；隱藏個人 `Collections`、`Keyword Tracking` 與書籤按鈕。
  - **Viewer (User) 視角（預設首頁：`Message Search`）**：唯讀顯示 `Your Account: <user_name>`（不可冒用其他使用者），顯示 `Message Search`（跨頻道查詢）、`Event Search`（本人發起事件）、`Collections`、`Keyword Tracking` 與書籤收藏按鈕。
- **Admin 角色（站台管理員，`is_admin = true`）**：
  - 僅當後端 `GET /api/auth/me` 回傳 `is_admin: true`（由環境變數 `ADMIN_TWITCH_LOGINS`／`ADMIN_USER_IDS` 控管）時，側邊欄角色切換器才會顯示 `Admin` 選項（即使該管理員尚未授權為實況主亦可使用）。
  - **Admin Overview（`AdminOverviewView.vue`）**：顯示全站已授權實況主總數、OAuth Token 健康狀態分佈、分開統計之 **Events Indexed**（非聊天事件）與 **Messages Indexed**（聊天訊息）、搜尋與健康狀態篩選器、頂部與單列 **Sync Followers** 按鈕（呼叫 `POST /api/admin/sync-followers` 手動觸發全站或單一實況主之每日追隨者同步並以 Toast 回報結果），以及可一鍵點擊 **Inspect** 進入任一實況主工作區的目錄表格。
  - **Admin Inspection Mode（唯讀檢視）**：點選 **Inspect** 後，`App.vue` 頂部顯示琥珀色 **Admin Inspection Banner**（附帶快速切換其他實況主的下拉選單與 **Back to All Broadcasters** 按鈕），側邊欄展開該實況主之 5 個分頁（`Dashboard`、`Message Search`、`Event Search`、`Analytics`、`Stream Management`）；其中 `StreamManagementView.vue` 於檢視他人頻道時自動隱藏 Tag 新增／刪除與場次標籤變更按鈕，並與後端 `403` 寫入保護雙重確保唯讀安全。
- **完整撤銷、登出與切換角色自動導向**：
  - 點擊 **Revoke Broadcaster**（`POST /api/auth/broadcaster/revoke`）：後端呼叫 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷實況主 OAuth Token、刪除 EventSub 訂閱並將 `is_broadcaster` 設回 `FALSE`，保留基本登入退回 Tier 2 User 層級（若原本停留在實況主頁面則自動導回 `Message Search`）。
  - 點擊 **Revoke All & Disconnect**（`POST /api/auth/revoke`）：後端呼叫 Twitch `POST https://id.twitch.tv/oauth2/revoke` 撤銷目前持有的**所有** OAuth Token、取消 EventSub 訂閱、將 `is_broadcaster` 設為 `FALSE` 並清除 `tw_session` Cookie，立即鎖定所有登入與實況主功能退回 Tier 1 Guest 層級（自動導回 `Message Search`）；同時可點擊 **Manage on Twitch ↗**（`https://www.twitch.tv/settings/connections`）於 Twitch 官方連線設定頁檢視。
  - 點擊 **Logout**（`POST /api/auth/logout`）：清除 `tw_session` Cookie，同時鎖定 Broadcaster 與 User 專屬功能退回 Tier 1 Guest 層級（自動導回 `Message Search`）。
  - 在 Tier 3 切換角色時，若位於目標角色不支援的頁面會自動導向預設首頁（`Broadcaster -> Dashboard`、`Viewer -> Message Search`）；若位於共用頁面（`Message Search` 或 `Event Search`），則留在原頁並自動切換查詢範圍。

---

## 3. Mock 模式與真實後端連線切換

`src/api/index.js` 透過環境變數 `VITE_API_MODE` 控制資料來源：
- **獨立前端展示模式**：`VITE_API_MODE=mock`（使用記憶體狀態，點擊收藏或新增 Tag 皆可即時互動；點擊側邊欄底部的 **Login with Twitch** 會透過 `mockApi.loginMockTwitch()` 模擬 Tier 2 基本登入，再點擊 **Authorize Broadcaster** 透過 `mockApi.authorizeMockBroadcaster()` 模擬 Tier 3 實況主授權，並支援模擬撤銷與登出，方便離線預覽三層權限切換）。
- **串接真實 FastAPI 後端（預設）**：本機開發使用 `VITE_API_MODE=http` 且 `VITE_API_BASE_URL=http://localhost:8000/api`；透過根目錄 `Dockerfile` 建置並部署至 Railway 單服務容器時，建置階段會設定 `VITE_API_BASE_URL=/api`，由 FastAPI 同源託管 `frontend/dist` 與 `/api/*`，免除跨來源設定。
- **臨時以指令列切換為 Mock 模式**：
  - **macOS / Linux（`zsh` / `bash`）**：`VITE_API_MODE=mock npm run dev`
  - **Windows（`PowerShell`）**：`try { $env:VITE_API_MODE="mock"; npm run dev } finally { Remove-Item Env:VITE_API_MODE -ErrorAction SilentlyContinue }`
  - **Windows（`CMD`）**：`set "VITE_API_MODE=mock" && npm run dev & set "VITE_API_MODE="`
- **雙開前端併行展示技巧**：開啟兩個瀏覽器分頁連向 `http://localhost:5173`，登入後在分頁 A 進行收藏、關鍵字追蹤或標記場次 Tag，於分頁 B 點擊 `Sync` 即可驗證伺服器端狀態同步與併行控制。

---

## 4. 啟動與建置指令（Windows / macOS / Linux 通用）

以下逐行指令在 **Windows（PowerShell / CMD）**、**macOS** 與 **Linux** 完全一致（注意：Windows 內建 PowerShell 5.1 不支援 `&&` 串接，請逐行執行或以 `;` 分隔）：

```bash
cd frontend
npm install

# 啟動開發伺服器 (http://localhost:5173)
npm run dev

# 執行正式版編譯檢查
npm run build
```

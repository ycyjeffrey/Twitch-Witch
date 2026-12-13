# 前端

Vue 3、Vite、Tailwind CSS v4 與 Chart.js。開發介面位於 `http://localhost:5173`，透過 API 存取 FastAPI；前端不直接連線資料庫。

## 1. Vue 元件結構

`.vue` 檔案包含三個部分：
- `<script setup>`：狀態、API 呼叫與操作函式。
- `<template>`：畫面，以 `v-model` 綁定輸入、`@click` 綁定操作。
- Tailwind classes／`<style>`：樣式。

## 2. 目錄與頁面

| 位置 | 用途 |
|---|---|
| `src/App.vue` | 主畫面、身份載入、導覽限制與通知 |
| `src/composables/useSession.js` | 登入狀態、角色、檢視頻道與頁面草稿 |
| `src/composables/useSearchPagination.js` | 搜尋分頁、過期回應防護與重試 |
| `src/composables/useCollectionActions.js` | 同步列表與對話的收藏狀態 |
| `src/composables/useI18n.js`、`src/i18n/` | 英文／繁體中文；語系保存在 `localStorage['tw_locale']` |
| `src/utils/time.js` | 共用 Asia/Taipei（UTC+8）格式化 |
| `src/api/index.js` | HTTP／前端獨立 Mock API 切換 |
| `src/api/mockData.js` | 前端獨立預覽資料 |
| `src/components/` | 導覽、日期輸入、使用者查找、分頁、對話及追隨變動 |

| 頁面 | 操作 |
|---|---|
| Message Search | 訊息條件搜尋、更新、上下分頁、對話展開與收藏 |
| Event Search | 個人／頻道事件篩選及參與統計；退追另見追隨變動 |
| Collections | 本人收藏的類型篩選、排序與取消 |
| Keyword Tracking | 本人關鍵字新增、暫停／恢復、刪除及命中查詢 |
| Dashboard | 頻道每日事件趨勢、指標與最近事件 |
| Analytics | 頻道統計、對話／搜尋行為、標籤成效、時間軸與互動觀眾榜 |
| Stream Management | 檢視 EventSub 同步場次；標籤新增、編輯、刪除、套用及篩選 |
| Admin Overview | 頻道目錄、token／scope 狀態、統計、追隨同步與頻道檢視 |

`UserLookupInput` 以 250 ms 延遲觸發查找，不預先載入所有使用者。`DateFilterInput` 處理日期輸入／清除，`SearchPagination` 共用上下分頁。`ThreadModal` 呈現對話；`FollowerChangesDrawer` 顯示每日追隨／流失；`MockEventDrawer` 提供事件模擬。

### 2.1 角色與操作邊界

| 身份／視角 | 可用頁面與範圍 |
|---|---|
| Guest | Message Search，唯讀、不可收藏 |
| Viewer | 訊息跨頻道搜尋、本人 Event Search、Collections、Keyword Tracking |
| Broadcaster | 本人頻道 Dashboard、Message Search、Event Search、Analytics、Stream Management；個人收藏須切回 Viewer |
| Admin | Admin Overview；Inspect 後可讀取選定頻道的五個主播頁面，檢視他人頻道不能寫入 |

操作身份來自登入帳號。`useSession.js` 的角色規則用於選單、`navigate()` 與畫面渲染；切換角色時依規則保留頁面或回預設頁，後端另驗證存取權限。

登入與授權操作：
1. **Login with Twitch**：基本登入，不請求 EventSub 權限。
2. **Authorize Broadcaster**：取得主播授權、啟用主播視角及 EventSub 訂閱。
3. **Revoke Broadcaster**：撤銷主播 token／訂閱，保留基本登入。
4. **Revoke All & Disconnect**：撤銷持有的 token、清除登入，回到 Guest。
5. **Logout**：清除網站登入，不等同撤銷 Twitch 授權。

Admin 由後端 `is_admin` 判定，Inspect 模式提供頻道切換與返回目錄。

**Demo Admin Login** 在後端 Mock 或 `ENABLE_DEV_LOGIN=true` 時顯示；**Event Simulator** 只在 Mock 啟用。

場次由 `stream.online`／`channel.update`／`stream.offline` 同步。Tag 編輯帶入 `expected_updated_at`，遇到 `409` 依提示載入最新資料再試。

## 3. Mock 與 HTTP 模式

| 設定 | 行為 |
|---|---|
| 預設 `VITE_API_MODE=http` | 前端呼叫 FastAPI |
| 本機 `VITE_API_BASE_URL=http://localhost:8000/api` | 前後端分開執行 |
| 部署時 `VITE_API_BASE_URL=/api` | FastAPI 同源提供前端與 API |
| `VITE_API_MODE=mock` | 使用前端記憶體資料，可模擬登入／授權／撤銷，不驗證真實資料庫 |

[README 方式 C](../README.md#方式-c免-docker-離線-mock-模式) 使用的是「FastAPI 後端 Mock」，與前端獨立 Mock 不同；前者保留 HTTP 路徑，只以後端記憶體取代資料庫。

前端獨立 Mock 的啟動方式：

```bash
# macOS / Linux，在 frontend 目錄
VITE_API_MODE=mock npm run dev
```

```powershell
# Windows PowerShell，在 frontend 目錄；結束後還原環境變數
try {
  $env:VITE_API_MODE="mock"
  npm.cmd run dev
} finally {
  Remove-Item Env:VITE_API_MODE -ErrorAction SilentlyContinue
}
```

```cmd
rem Windows CMD，在 frontend 目錄
set "VITE_API_MODE=mock" && npm.cmd run dev & set "VITE_API_MODE="
```

跨分頁版本衝突展示見 [README](../README.md#雙分頁併行控制展示樂觀鎖-409-conflict)。

## 4. 啟動與建置

完整前後端啟動見 [README](../README.md)。以下從專案根目錄執行，依賴已安裝時略過安裝指令。

macOS／Linux：

```bash
cd frontend
npm install
npm run dev
# 正式建置：
npm run build
```

Windows PowerShell／CMD：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
# 正式建置：
npm.cmd run build
```

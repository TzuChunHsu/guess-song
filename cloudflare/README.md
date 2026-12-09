# 耳熟能詳 Cloudflare 連線測試

這是獨立的測試環境。直接開啟 [完整遊戲預覽](https://cloudflare-preview.songla.pages.dev/) 就能遊玩。首頁預設連到已部署的測試 Worker，好友對戰和每日榜使用這個環境的資料。保留 Firebase 舊版路徑，沒有匯入歷史成績或切換正式站。若要在本機開發，建議使用 Node.js 24（最低 22.12）。以下指令從 repo 根目錄開始。

## 在本機試用

```bash
git fetch origin
git switch cloudflare-preview
cd cloudflare
npm ci
npm run dev
```

等 Wrangler 顯示 Ready，打開 [連線測試](http://127.0.0.1:8787/)，按「開始測試」。不用 Cloudflare 帳號。保留 8787 給 Worker、8888 給本機遊戲，兩個服務只監聽本機。測試結束按 Ctrl+C。

五項全綠後點「開啟好友對戰測試版」。在另一個無痕視窗打開同一個測試版網址，使用不同暱稱和相同房號。確認雙方都看得到對方，房主離開後另一位應接任。手機連不上電腦的 127.0.0.1，跨裝置測試請先部署。

## 部署到自己的 Cloudflare 帳號

1. 在 Cloudflare Dashboard 的 Workers & Pages 確認已設定 workers.dev 子網域。確認帳號沒有同名的 `guess-song-cf-preview` Worker，以免覆蓋。首次部署請選擇正確的測試帳號。
2. 保持 Pages 專案 `songla` 的 production branch 為 `main`。在 Pages 的 Settings → Builds & deployments 或 Branch control，確認允許 `cloudflare-preview` 分支的 Preview deployment。只有遊戲前端需要這個 Pages 預覽，五項連線測試可直接在 Worker 上執行。
3. 在已執行 `npm ci` 的 cloudflare 目錄執行以下指令。在瀏覽器完成 OAuth。若有多個帳號，可在自己的終端設定 `CLOUDFLARE_ACCOUNT_ID` 來選擇。

```bash
npx wrangler login
npx wrangler whoami
npx wrangler deploy --dry-run
npm run deploy
```

4. 開啟部署輸出的 `https://guess-song-cf-preview.<你的子網域>.workers.dev/`。直接按「開始測試」。若要診斷連線，可使用 [Pages 分支測試頁](https://cloudflare-preview.songla.pages.dev/cloudflare/public/)，請在該頁填入完整 Worker 網址。不要填入 Token、密碼或 Firebase 憑證。
5. 若 Worker 測試通過、Pages 連線失敗，確認 Pages 分支別名正好是 `cloudflare-preview.songla.pages.dev`。請使用分支別名，隨機部署 ID 不在允許清單。若改名，請同步更新 wrangler.jsonc、public/check.js、src/battle.js 和 index.html。遇到 429 請稍候一分鐘再試。可在本機執行 `npx wrangler tail` 查看錯誤，分享時先移除識別資訊。

Wrangler 設定檔會建立兩個 SQLite Durable Object bindings 與初始 migration，不需要另建 D1、KV、R2 或設定正式網域路由。只部署 Worker 程式與 public 內的測試頁。請勿將 .dev.vars、.env、Cloudflare 認證或本機 .wrangler 資料提交到 Git。

## 驗證

保留 npm run dev，在另一個終端進入 cloudflare 目錄。

```bash
npm test
python -m pip install playwright
python -m playwright install chromium
python test/browser.py
```

Node 測試使用本機 API，包含輸入限制、跨來源、房間權限、問答狀態、同時提交、重複計分、日期及排行榜隔離。Playwright 用桌機與手機寬度測試兩個入口、兩位玩家的大廳同步、心跳、強制斷線重連、重新加入、房主交接與每日榜 UI。可用 CHROMIUM 環境變數指定本機 Chromium。測試阻擋外部請求，不測試第三方媒體播放。

## 資料與限制

- 一個房號對應一個 Room。HTTP 負責建房、加入與狀態更新。WebSocket 首次連線送出快照，後續只傳變更。新版每 8 秒使用 Cloudflare 自動 ping/pong，單次 ping 不會執行 Room 的訊息處理函式、不寫 SQLite、不廣播。加入、離開或逾時才更新在線名單。Room 以 alarm 檢查約 32 秒的連線有效期，排程 alarm 本身仍有 SQLite 寫入。房主連線關閉後有 15 秒重連時間，逾時由最早加入且在線的玩家接手。所有玩家離線 5 分鐘後回收房間。短暫斷線使用退避重連。舊分頁仍可用原有心跳格式，回覆只傳給發出心跳的分頁。
- 每個台灣日期對應一個 Board。SQLite 主鍵防止同一裝置 ID 重複提交，伺服器檢查分數、答對數與排序值，回傳前十名、總人數和個人排名資料。首次開啟已有成績的榜單時會補算一次總人數，之後由 SQLite trigger 隨成功新增更新。前十名與總人數在該日期的 Board 共享 30 秒快取，新成績會立即清除快取。前端只查到「100+」顯示門檻，個人名次仍依玩家分開查詢。測試頁使用 /probe，遊戲用 /api，兩者的房間與榜單隔離。
- 預覽限制每房 64 位玩家、128 條連線。HTTP 與握手按來源 IP 設定每分鐘 300 次的區域限流，共用網路可能受影響。這不是帳單上限。測試成績會留在測試 Worker，沒有自動搬到正式資料庫。
- 仍由用戶端計分，清除瀏覽器資料可產生新裝置 ID，尚未提供防作弊保證。正式切換前需另做跨地區、尖峰負載、實際帳單和資料移轉驗證。

[Durable Objects 官方指南](https://developers.cloudflare.com/durable-objects/get-started/) · [WebSocket](https://developers.cloudflare.com/durable-objects/best-practices/websockets/) · [Rate Limiting](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)

## 用量基準

用獨立的 `/probe` 房間重現雙人閒置約 40 秒，記錄 Worker 版本、UTC 起訖時間、HTTP 請求、WebSocket 連線和訊息總數。腳本支援舊版心跳和新版自動 ping/pong，結束後會清掉自己的測試房。

```bash
npm run usage:baseline
npm run usage:baseline -- https://guess-song-cf-preview.xuzijun0201.workers.dev
```

| 環境 | 版本及測試起訖 UTC | 送出 | 回覆和房間更新 |
|---|---|---|---|
| 雲端改版前 | `25ec4d49`，2026-12-09 03:19:52–03:20:33 | 兩人共 20 次心跳 | 40 則房內心跳更新，兩人各收到 20 則 |

在 Cloudflare Dashboard 用相同 UTC 時段，記錄 Worker 的請求數、錯誤和延遲，並分別查 Room、Board 的 Durable Object requests、duration、SQLite rows read 和 rows written。比較流量相近的尖峰時段，再按房間數、玩家分鐘和榜單提交量解讀差異。兩個測試連線適合確認協定和對照版本，尖峰容量需要另做有上限的測試。使用 Cloudflare 帳單用量核對費用。

Workers Logs 以 5% 取樣啟用，關閉每次呼叫的內建 log。自訂記錄含 `api_error` 的資源類型、方法及狀態，以及房主接管和房間回收事件。程式不記錄玩家身分、房號、WebSocket 指定的 session token 或排行榜資料。自訂 log 用於診斷，Dashboard 的計量用於用量比較。

Firebase 的資料需使用已授權的 Firebase CLI 在台灣尖峰收集。

```bash
firebase database:profile --project guess-song-f9971 --duration 60
```

對照 `/rooms`、`/rooms/*/p`、`/daily`、`/dailyN` 和舊 `/board` 的讀取、寫入與廣播。Profiler 用於定位路徑，費用看 Firebase／Google Cloud Billing。比對前後請保留採樣時間、前端版本和同時在線數。設定預算告警可提供通知，服務與計費會繼續。

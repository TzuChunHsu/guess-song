# 耳熟能詳 · Cloudflare 後端（好友對戰＋每日排行榜）

好友對戰的房間、每日挑戰的排行榜，從 Firebase Realtime Database 搬到 Cloudflare Workers + SQLite Durable Objects。
遊戲本身（題庫、介面、計分、排行榜規則）沒有改，只換了「資料存在哪、怎麼連」。

沿用 `cloudflare-preview` 分支的 Worker（每房一個 Room、每個台灣日期一個 Board、WebSocket、自動 ping/pong、伺服器端判斷誰在線上與房主交接、權限檢查、限流、低取樣 log），在最新 main 上重新接起來，並加上三個環境、房間上限、空房回收設定和歷史成績匯入。

## 1. 三個環境

| | 正式 Production | 活動 Event | 測試 Staging |
|---|---|---|---|
| 網站 | songla.codegi.org、songla.pages.dev（Pages `songla`，main） | songla-event.pages.dev（Pages `songla-event`） | cloudflare-migration.songla.pages.dev（`songla` 的分支預覽） |
| Worker | `guess-song-production` | `guess-song-event` | `guess-song-cf-preview` |
| 部署指令 | `npx wrangler deploy --env production` | `npx wrangler deploy --env event` | `npx wrangler deploy` |
| 房間、排行榜資料 | 自己的 Durable Objects | 自己的 Durable Objects | 自己的（沿用既有測試資料） |
| 每位址每分鐘請求上限 | 600 | 3000（活動現場大家共用 Wi‑Fi） | 300 |

* 程式只有一份：`worker.js`、一份 `wrangler.jsonc`（頂層＝staging，`env.production`、`env.event`）。三個 Worker 的 Durable Objects 天生分開，活動房間進不了正式房間，活動成績寫不進正式排行榜。
* 網頁用自己的網址決定連哪個 Worker（`src/battle.js` 開頭），**連不上也不會改連別的環境或 Firebase**。
* 正式站暫時仍用 Firebase：`src/battle.js` 的 `CF_PRODUCTION = false`。切換那天改成 `true`（一行），見第 5 節。

### 只在 Dashboard 調的三個設定

Workers & Pages → 該 Worker → Settings → Variables and Secrets（純文字變數，不是 Secret）：

| 變數 | 正式 | 活動 | 沒設或格式錯 | 允許範圍 |
|---|---|---|---|---|
| `MAX_ROOM_PLAYERS` | 12 | 30 | 12 | 2–30（30 人以上沒測過，超過會被當成 30） |
| `MAX_ACTIVE_ROOMS` | 1000 | 5 | 1000 | 1–10000 |
| `EMPTY_ROOM_TTL_SECONDS` | 600 | 300 | 300 | 60–86400 |

* `wrangler.jsonc` 設了 `keep_vars: true`，而且**沒有**寫這三個變數，所以從 GitHub 自動部署不會蓋掉或刪掉你在 Dashboard 的值。改了立刻生效（每次請求都重新讀），不用重新部署。
* 人數上限調低時，已經在房間裡的人不會被踢；重新整理、斷線重連不會多佔一個位置。大廳滿了時，會先讓出已經離線的玩家（房主除外）的位置，跟 Firebase 版一樣。
* 房間數上限由一個很小的 `Registry` Durable Object 統一計數：建房時登記、房間關閉時釋放；萬一房間當掉沒釋放，30 分鐘沒續約就自動釋放。心跳不會碰它。

## 2. 第一次部署前，請你在 Dashboard 確認／修改

都在 Workers & Pages。改這些設定本身不會部署，也不影響正式玩家。

1. **Workers Paid 方案**（$5/月）：帳號 → Billing 確認已訂閱。Durable Objects 的 SQLite 免費方案也能跑，但超過免費額度會直接回錯誤。
2. **guess-song-cf-preview** → Settings → Build：
   * Branch：`cloudflare-preview` → 改成 **`cloudflare-migration`**
   * Root directory `/cloudflare`、Build command 空白、Deploy command `npx wrangler deploy`：不用改
   * 改完下一次推到這個分支就會部署測試 Worker（只影響測試環境）。
3. **guess-song-production** → Settings → Build：確認 Root directory `/cloudflare`、Build command 空白、Deploy command `npx wrangler deploy --env production`、Branch `main`。**合併進 main 時才會第一次部署**；部署會建立它自己的 Room／Board／Registry 資料空間。
4. **guess-song-event** → Settings → Build：之前顯示 Root `/`、Build `pnpm run build`，請改成 Root directory **`/cloudflare`**、Build command **空白**、Deploy command **`npx wrangler deploy --env event`**、Branch `main`。
5. **songla-event**（Pages）→ Settings → Build：Build command 從 `exit 1` 改成 **`sh cloudflare/build-event.sh`**，Build output directory 維持 **`dist-event`**，Root directory 維持空白。這個腳本只複製正式站的公開檔案（index.html、previews.json、圖示），網頁自己認得 songla-event.pages.dev 而連活動 Worker。
6. 三個 Worker 的 **Settings → Builds → Non-production branch builds**：建議關掉 production／event 這兩個的非正式分支建置（推到 `cloudflare-migration` 時它們會試著建一個不會上線的版本，通常會因名稱不符而失敗，無害但會寄失敗通知）。

## 3. 推到 GitHub 會發生什麼

* 推 `cloudflare-migration`：Pages `songla` 會建一個**分支預覽** https://cloudflare-migration.songla.pages.dev （正式站不變）；`songla-event` 若允許分支預覽也會建一個（建置指令還是 `exit 1` 的話會失敗，無害）；做完第 2 節第 2 點後，測試 Worker 會部署。GitHub Actions 沒有工作會在這個分支跑。
* 合併進 main（需要你另外同意）：正式、活動兩個 Worker 第一次部署；正式站重新部署但 `CF_PRODUCTION = false`，所以**玩家還是用 Firebase**；活動站開始可以用。

## 4. 測試

全部在本機（wrangler dev）跑，沒有碰任何雲端資源。

| 測試 | 指令 | 結果 |
|---|---|---|
| Worker API（preview 原有：權限、驗證、同時提交、排行榜、自動 pong、房主交接） | `node --test test/worker.test.js` | PASS 6/6 |
| 房間人數 12：11、12 可進，第 13 人被拒 | `node --test test/limits.test.js`（MAX_ROOM_PLAYERS=12） | PASS |
| 人數 20、30：同上；同時搶最後一個位置只有一人成功；重連不多佔位置 | 同上（20 與 30 各跑一次） | PASS |
| 房間數 5：第 6 間被拒、同時開也不會超過、關掉一間就能再開 | 同上（MAX_ACTIVE_ROOMS=5） | PASS |
| 空房到期回收並釋放名額 | `REAP=1 node --test test/limits.test.js`（TTL=60） | PASS |
| 設定格式錯誤（abc、-3、0、500、99999999、沒設） | `/health` 回報的實際值 | PASS（退回預設或夾在範圍內） |
| 每個網址只連自己的後端；後端掛掉時排行榜顯示讀不到、單人遊戲照玩；`CF_PRODUCTION` 開關 | `python3 cloudflare/test/hosts.py` | PASS 40/40 |
| 好友對戰完整流程（建房、邀請、同步、計分、最快加分、斷線、晚加入、重新整理、房主接手、暫停與回房、最後一人離開刪房） | `ERG_CF=http://127.0.0.1:8787 python3 tests/run_battle.py index.html src/bank.txt` | PASS 70/70 |
| 換歌、副歌模式、電視主持、猜劇名 | 同上換成 run_battle_swap / chorus / run_tv / run_battle_work | PASS 17、10、33、22 |
| preview 原有瀏覽器測試（桌機＋手機寬度、自動 pong、重連、背景暫停、房主交接、每日榜、分享連結） | `node dev.js` 後 `python3 test/browser.py` | PASS |
| 歷史成績匯入（合成資料：舊新格式、重複、無效、同分、重跑） | `node --test test/import.test.js` | PASS 3/3 |
| 既有回歸測試（Firebase 路徑，正式站目前的狀態） | `tests/run_*.py` 全部 25 個，main 與本分支各跑一次 | PASS，兩邊結果完全相同 |
| Wrangler dry-run 三個環境 | `npx wrangler deploy --dry-run [--env production|event]` | PASS |

`run_room_names`、`run_battle_versions`、`run_battle_connections` 直接改 Firebase 假資料庫（預填名單、ETag、舊版房間、串流斷線），只適用 Firebase；Cloudflare 的對應行為由 limits.test.js 和 browser.py 測。

### 本機負載測試（`scripts/load-test.js`，一場 10 首，僅限本機）

本機一台電腦同時扮演伺服器和所有玩家，數字只代表程式行為，不代表 Cloudflare 的實際承載。

| 房間 × 人數 | HTTP 請求 | 錯誤 | HTTP p50／p95 | 寫入送達全房 p50／p95 | 推給玩家的訊息 | 推給玩家的資料 |
|---|---|---|---|---|---|---|
| 1 × 1 | 32 | 0 | 12／21 ms | 10／22 ms | 33 | 9 KB |
| 1 × 2 | 43 | 0 | 8／15 ms | 6／16 ms | 87 | 22 KB |
| 1 × 6 | 87 | 0 | 8／13 ms | 7／12 ms | 513 | 141 KB |
| 1 × 12 | 153 | 0 | 9／15 ms | 8／15 ms | 1,782 | 642 KB |
| 1 × 20 | 241 | 0 | 10／16 ms | 9／16 ms | 4,670 | 2.2 MB |
| 1 × 30 | 351 | 0 | 12／19 ms | 11／19 ms | 10,155 | 6.5 MB |
| 5 × 30 | 1,755 | 0 | 18／61 ms | 15／50 ms | 50,775 | 33 MB |

每次寫入都推給房裡所有人，所以訊息數約和「人數²」成正比；30 人房一場每人約收 220 KB。Cloudflare 不收 Worker 送出去的訊息和流量費，但這對玩家的行動數據有影響，30 人是目前測過的上限。

## 5. 正式切換（需要你批准）與歷史成績

1. 你在 Firebase Console 匯出整個資料庫 JSON、保存規則（不要放進 GitHub）。記下 main 目前的 commit。
2. 合併 `cloudflare-migration` → main：正式／活動 Worker 部署，正式站仍是 Firebase。打開 `https://guess-song-production.xuzijun0201.workers.dev/` 的連線測試，五項全綠。
3. 歷史成績：在 guess-song-production 加一個 **Secret** `IMPORT_TOKEN`（隨意 32 字以上的字串），然後在 GitHub Actions 或任何有 Node 的地方：
   `IMPORT_TOKEN=... node cloudflare/scripts/import-firebase.js --firebase https://guess-song-f9971-default-rtdb.firebaseio.com --from 20261208 --apply https://guess-song-production.xuzijun0201.workers.dev`
   （或 `--file export.json`，舊的 `board/` 格式也讀）。先不加 `--apply` 跑一次看筆數。每天分批匯入、可重跑（已有的裝置會跳過）、匯入後自動比對人數、前十名、隨機 20 筆的名次。完成後刪掉 Secret。
4. 改 `CF_PRODUCTION = true`（一行），合併。正式站從此只連 Cloudflare。**切換前一刻**再跑一次第 3 步（只會補上這段時間新增的成績）。
5. 進行中的房間：舊分頁繼續用 Firebase，重新整理後才進 Cloudflare，兩邊的房間互不相通、不會互相寫入衝突；建議在深夜人少時切換。
6. Firebase 保留 7–14 天不要刪。`每日挑戰排名快照` 這個 GitHub Actions 在切換後就用不到（Cloudflare 版排行榜直接算精確名次），可以停用。

**回復**：改回 `CF_PRODUCTION = false` 合併即可回到 Firebase。注意切換期間在 Cloudflare 上傳的成績只在 Cloudflare，不會自動回到 Firebase（需要時可再寫一個反向匯出）。

### 和 main 的排行榜規則差異（只在 Cloudflare 版）

* 名次＝比你高分的人數＋1（同分同名次），和 main 一樣；Cloudflare 版直接算精確名次，不需要 100 筆分頁和 rankings/ 靜態快照。
* 某天的榜在**隔天 00:15（台灣時間）結算**，之後不能再上傳那一天（main 的快照也在 00:15 結算，晚交的成績不列入最終排名；這裡改成直接拒收並提示「已經結算」）。也不能上傳未來的日期。
* 分數上限 20,000，和 Firebase 規則一致。

## 6. 成本估算（估算，不是實測帳單）

價格：Workers Paid $5/月含 1,000 萬次請求；Durable Objects 每月含 100 萬次請求（之後每百萬 $0.15，含 HTTP、WebSocket 訊息以 20:1 計、alarm）、40 萬 GB-s 執行時間（之後每百萬 $12.50）、SQLite 讀 250 億列／寫 5,000 萬列、5 GB 儲存。送出去的 WebSocket 訊息不收費，Worker 沒有流量費。

假設：每日活躍玩家中 25% 玩好友對戰、每人一天 2 場、每房平均 4 人、一場 10 首約 6 分鐘；一場約 100 次 Durable Object 請求（加入、題目、作答、alarm）和約 100 列寫入；玩每日挑戰的人平均讀 3 次排行榜、上傳 1 次；8 秒一次的 ping 由 Cloudflare 自動回覆、不喚醒程式（是否計入請求數以實際帳單為準，最壞情況每位線上玩家每小時多 450 則，20:1 計價後約 23 次請求）。

| 每日活躍 | 對戰場次／月 | DO 請求／月 | SQLite 寫入／月 | 預估月費 |
|---|---|---|---|---|
| 100 | 375 | 約 4 萬 | 約 4 萬 | $5（基本費） |
| 500 | 1,900 | 約 20 萬 | 約 20 萬 | $5 |
| 1,000 | 3,750 | 約 40 萬 | 約 40 萬 | $5 |
| 5,000 | 1.9 萬 | 約 210 萬 | 約 200 萬 | 約 $5.2 |
| 10,000 | 3.75 萬 | 約 420 萬 | 約 400 萬 | 約 $5.5 |

活動（5 房 × 30 人、每房 10 場）：約 1.8 萬次請求，可以忽略。三個環境共用同一個帳號的額度與 Spending Limits，活動用量高也會吃到正式環境的額度。Firebase 的費用主要來自下載流量（12/7–12/8 一天 130 GB），Cloudflare 沒有這項；但因為沒有雙方同期的實際帳單，這裡不估算節省比例。上線後請在 Dashboard 用相同時段核對 Requests、Duration、Rows written。

## 7. 安全性

* 寫入要帶玩家 ID 和 session token（每個分頁一組），只有房主能改設定、題目、進度；玩家只能寫自己的答案和分數。CORS 只放行該環境的網站，但不靠它驗證身分。
* 輸入用 zod 檢查欄位與長度；請求本體最多 32 KB、房間最多 400 KB；每位址每分鐘有上限。
* 每日榜：一台裝置一天一筆（資料庫主鍵擋重複）、分數上限、k＝分數×10＋答對數、只收當天。
* 匯入端點平常關閉，只有設了 `IMPORT_TOKEN` Secret 才開。
* Log：5% 取樣，不記錄玩家 ID、房號、token、排行榜內容；記錄 API 錯誤、房間滿、房間數上限、空房回收、房主交接、匯入筆數。
* 既有限制（沒有改）：分數由瀏覽器計算、清除瀏覽器資料就有新裝置 ID，所以每日榜沒有防作弊保證，和 Firebase 版相同。

## 8. 本機開發

```bash
cd cloudflare && npm ci
node dev.js                       # Worker 在 8787、遊戲在 8888；打開 http://127.0.0.1:8787/ 做連線測試
# 遊戲：http://127.0.0.1:8888/?cf=http://127.0.0.1:8787
npx wrangler dev --var MAX_ROOM_PLAYERS:30 --var MAX_ACTIVE_ROOMS:5    # 模擬活動設定
```

Node 22 以上。不要把 `.dev.vars`、`.env`、Firebase 備份或 token 放進 Git。

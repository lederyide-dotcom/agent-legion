# spec：產品開發經理 agent 第一階段 — `legion pm` 看得清、記得住、算得出

版本：v0.1｜日期：2026-12-13｜作者：DavidY-tw（AI 草擬）｜repo：`D:\202611_agent-legion`
設計稿：`03_docs/design_pm_agent.md`（推薦方案 A＋：判斷放技能，邊界與帳放 Legion 程式）
本 spec 只涵蓋設計稿第 11 節的「階段一」。

## 最終目標（為什麼做）
David 同時有多個專案（Legion、Open WebUI 工程文件問答檢查台、空品監測網頁），目前靠主控 session 臨場當總指揮推進。要把這個角色正式化成「產品開發經理 agent」：它只負責定下一步、拆解、派工、驗收、記錄、報告與請示，寫程式與審查交給專職子代理；David 只在權限邊界內的事被打擾，且打擾次數、等人時間、驗收品質都量得到。
成功樣貌（最終）：David 每週只收到少數幾次彙整好的請示；每個「完成」都有 PM 親自重跑的證據；額度用完或排程停擺時，下一次醒來的第一行就會說。

## 本次任務（第一階段）
在 Legion repo 內新增 `legion pm` 子命令群與一張只追加的帳本表，加上晨報一節與 PM 技能草稿。**不呼叫任何模型、不自動派工、不新增排程。**

1. **`pm_events` 表**（Postgres，`src/legion/db.py` 的 DDL）
   - 欄位：`id BIGSERIAL`、`ts TIMESTAMPTZ DEFAULT clock_timestamp()`、`round_id TEXT`、`kind TEXT`、`project TEXT`、`item_id TEXT`、`detail JSONB`。
   - `kind` 限定：`round_start`、`round_end`、`snapshot`、`resources`、`lock_acquire`、`lock_release`、`lock_steal`、`dispatch`、`verify`、`review`、`close`、`ask`、`answer`、`guard`。
   - 只追加：trigger 擋 UPDATE／DELETE／TRUNCATE（沿用 `task_events`、`facts` 的做法）。
2. **`legion pm log <kind> --round <id> [--project] [--item] --detail <json>`**：入帳；依 kind 檢查必要欄位（例：`verify` 必須有 `claim`、`rerun`、`overturned`（布林）；`ask` 必須有 `ask_item_id` 與 `options`；`answer` 必須有 `ask_item_id`；`dispatch` 可帶 `tokens`、`duration_s`、`cost_usd`），缺欄位 exit 2、不寫入。
3. **`legion pm snapshot [--out <path>]`**：讀 `03_docs/portfolio.md`（路徑可用 `LEGION_PORTFOLIO` 覆寫）＋每個專案的新鮮度訊號（`03_docs/spec.md` 未勾驗收數、最新 `02_data/verify_*.md` 日期、`progress.md` 最後 commit 時間、git 分支／HEAD／是否有未提交變更／領先 main 數）＋ Legion DB（WAIT_HUMAN、近 36 小時 HALT）＋ `pm_events`（上一輪時間與距今小時數、未關閉 dispatch、未回覆 ask 數與最久天數）。輸出 JSON。
   - git 一律 `git --no-optional-locks -C <絕對路徑>`，不得改到任何 repo 的 `.git/index`。
   - portfolio.md 缺必要資訊（專案代號或 repo 絕對路徑）→ exit 2 並說明缺什麼；其他欄位缺 → 標 `missing`，依設計稿 2.3 的預設處理，不猜值。
4. **`legion pm rank [--snapshot <path>]`**：依規則排出兩份清單——`ai_next`（AI 可做的項目，依序）與 `asks`（等 David 的項目，彙整用）。排序：①有期限者在前、期限近者先 → ②等人項目先進 `asks` → ③投入少、效益大者先（S／M／L 對 H／M／L）→ 同層停滯天數長者先 → 編號小者先。每項附「排在這裡的理由」字串。
5. **`legion pm resources`**：GPU（`nvidia-smi`，沒有就 `null`、不報錯）、RAM、CPU、各磁碟剩餘；依設計稿 6.3 門檻輸出 `heavy_ok`、`gpu_ok` 與不通過原因。
6. **`legion pm lock acquire|release|status`**：鎖檔路徑預設 `C:\Users\User\AppData\Local\Temp\claude\s\618788463740\scratchpad\heavy.lock`，可用 `LEGION_HEAVY_LOCK` 覆寫。原子建立、JSON 內容、非 JSON 內容視為有人持鎖、過期不自動搶（`--steal-stale` 才搶並入帳 `lock_steal`）、只有持有者（`--owner` 相同）能 release。
7. **`legion pm guard --record|--check --round <id>`**：record 記下 portfolio 內每個 repo 的 HEAD、目前分支、`git status --porcelain` 雜湊；check 比對並列出變更的 repo，可用 `--expect <repo代號>:<分支>` 標出本輪預期會變的；結果入帳 `guard`。
8. **`legion pm metrics --week <YYYY-Www> [--append-metrics]`**：依設計稿第 8 節算五項指標（打擾次數、一次通過比例、推翻比例、等人平均時間＋未回覆數與最久天數、每個驗收項花費中位數與最大值），台北時區、ISO 週；`--append-metrics` 時追加到 `02_data/metrics.csv`。
9. **晨報**：`brief.collect()` 加 `pm` 區塊（上次輪次距今小時數、未回覆請示數與最久天數、heavy.lock 狀態）；`render()` 加一節；`headline()` 只在「超過 26 小時沒有 PM 輪次（且曾有過輪次）」或「有請示超過 3 天未回覆」時加字，其餘情況輸出與現在完全相同。
10. **PM 技能草稿**：`03_docs/skills/pm-manager-tw/SKILL.md`，章節：定位、每輪流程、派工說明範本、核對規則、權限邊界、模型分工、資源規則、請示格式、交接。派工與隔離環境以節名引用 `dev-orchestrator-tw`，不複製其內容。**只寫檔，不安裝、不上傳**（安裝屬 P-2，由 David 決定）。
11. **README** 補 `legion pm` 子命令說明（README 覆蓋測試會檢查）。
12. **一次真實唯讀試跑**：對實際 portfolio.md 與三個專案跑 `guard --record` → `snapshot` → `rank` → `resources` → `guard --check`，輪次報告寫到 `vault/AI/reports/pm-<日期>-<時分>.md`。

## 不在範圍內
- 呼叫任何模型、自動派工、投遞 `legion idea`（第三階段）。
- 新增或修改排程（`C:\Users\User\.claude\scheduled-tasks\` 一律不動；P-1）。
- 安裝或上傳技能（P-2）；額度外通知（P-3）。
- 修改 `03_docs/portfolio.md`、`dev-orchestrator-tw` 技能（主控 session 負責）。
- 修改 Legion 既有狀態機、`tasks`／`task_events`／`facts` 的欄位與狀態清單。
- 寫入 Legion 以外的任何 repo；對其他專案只有唯讀。
- 搬移 heavy.lock 位置（跨代理約定，由主控 session 決定）。

## 驗收標準（必須能自動驗證）
- [ ] **帳本只追加**：pytest（測試 schema）驗證 `pm_events` 的 UPDATE、DELETE、TRUNCATE 都被 trigger 擋下，INSERT 正常；正式庫以 `legion init-db` 套用後，`pm_events` 筆數套用前後不變且改刪被擋（結果寫 `02_data/verify_<日期>.md`）。
- [ ] **入帳欄位檢查**：pytest 表列案例：每個 kind 缺必要欄位 → exit 2 且筆數不變；完整 → exit 0 且讀回內容相同；`kind` 不在清單 → 被 CHECK 擋。
- [ ] **快照解析**：pytest 用暫存 git repo 與 fixture portfolio.md 驗證：專案數、每專案分支／HEAD／dirty／verify 日期正確；缺 repo 路徑 → exit 2；缺期限等欄位 → 標 `missing` 且用預設值。
- [ ] **快照唯讀**：pytest 驗證 snapshot 前後，fixture repo 的 `.git/index` 雜湊與修改時間不變、`git status --porcelain` 相同。
- [ ] **排序規則**：pytest 表列至少 8 個案例（有期限 vs 無期限、期限遠近、等人項目、S/H vs L/L、同層停滯天數、同分比編號）逐一比對 `ai_next` 與 `asks` 的順序，且每項有非空理由。
- [ ] **鎖正確**：pytest 驗證：20 個並行行程同時 acquire 恰好 1 個成功；非 JSON 內容視為持鎖；過期不搶、`--steal-stale` 才搶且產生 `lock_steal` 事件；非持有者 release 失敗且檔案仍在。全部只用 `LEGION_HEAVY_LOCK` 指向的暫存路徑，不碰真實鎖檔。
- [ ] **資源檢查**：pytest 以替身（mock）驗證：沒有 `nvidia-smi` 時 `gpu=null` 且 exit 0；RAM 可用低於門檻時 `heavy_ok=false` 並附原因。實機跑一次 `legion pm resources`，輸出貼進 verify。
- [ ] **guard**：pytest 用 2 個暫存 repo：一個在預期分支 commit、另一個新增未追蹤檔 → check 只把後者列為「非預期變更」。
- [ ] **指標可算**：pytest 用 fixture 事件（含跨週、跨時區邊界、未回覆請示、同一項多次 verify、推翻案例）驗證五項指標等於手算值（手算過程寫在測試註解）；`--append-metrics` 追加的列符合 `metrics.csv` 既有欄位。
- [ ] **晨報**：pytest 驗證 `pm` 區塊欄位存在；沒有輪次紀錄或距今 ≤26 小時且無超過 3 天的請示時，`headline()` 與改動前逐字相同；超過時 headline 含缺口小時數或最久天數。
- [ ] **技能草稿完整**：pytest 驗證 `03_docs/skills/pm-manager-tw/SKILL.md` 有第 10 項列的 9 個章節標題、含權限邊界六類關鍵字（花錢、刪除、對外發布、系統管理員、密碼與 key、專業領域判斷）、以節名引用 dev-orchestrator-tw。
- [ ] **README 同步**：`tests/test_readme_coverage.py` 通過（含新子命令）；`legion docs --check` 通過。
- [ ] **全套測試**：`.venv\Scripts\python.exe -m pytest -q` 全部通過（取 heavy.lock 後執行，資源與鎖時間記入 verify）。
- [ ] **真實唯讀試跑**：第 12 項跑完 exit 0；輪次報告存在且列出三個專案；`guard --check` 顯示 Open WebUI 檢查台與空品網頁兩個 repo 的 HEAD 與 porcelain 雜湊前後相同。若有不同，報告必須以 `git log`／`git reflog` 的時間與作者佐證是試跑期間其他代理造成（例如空品 repo `claude/optimize-2027` 上的 commit），並標「外部變更」；無法佐證即不通過。結果寫 `02_data/pm_readonly_check.txt`。
- [ ] **獨立審查**：code-reviewer 子代理（新 context）審查本階段 diff，必修清零；審查與修正紀錄寫入 verify。

## 可以自行決定
- 子命令與參數名稱細節、模組切分（例如 `src/legion/pm.py` 或 `pm/` 套件）、JSON 欄位命名。
- portfolio.md 解析器的寫法（先讀主控 session 實際產出的檔案再決定）；與設計稿 2.3 不符的差異寫進 `02_data/pm/portfolio_contract_gap.md`。
- 資源門檻的確切數值（設計稿 6.3 為預設，依實測調整並寫理由）。
- 投入／效益的計分方式（只要排序規則的層級順序不變）。
- 輪次報告與晨報 `pm` 一節的版面。
- 測試用替身與 fixture 的設計。
- 是否另開分支或 worktree（建議 `claude/pm-phase1`），完成後依 Legion inbox 分工原則合併已驗證的分支。

## 必須停下來問我
（沿用全域 CLAUDE.md「推理與自主程度」與 Legion spec「必須停下來問我」）
- 新增或修改任何排程、Windows 工作排程器項目（P-1、P-3）。
- 安裝或上傳技能、MCP、plugin、hook（P-2）。
- 修改 Legion 既有表的欄位、狀態清單，或放寬任何風險規則與熔斷。
- 寫入 Legion repo 以外的路徑（Open WebUI 檢查台、空品網頁的 repo 一律唯讀；heavy.lock 只在取放鎖時寫）。
- 刪除任何資料、分支、worktree，或改寫 `pm_events`／`facts`／`task_events` 既有內容（正式庫套用 trigger 屬新增，不在此限）。
- 對外發布：push main、更新公開網站。
- 讀取 `.env`、金鑰、憑證；新增付費服務。
- 真實試跑時發現其他 repo 被改動且無法佐證來源。

## 環境與限制
- Windows 11 原生；Python 用 Legion 的 `.venv\Scripts\python.exe`；PowerShell 以 5.1 相容寫法為準。
- DB：`legion-db`（Docker，`127.0.0.1:55432`）；測試一律用獨立測試 schema，正式庫只在套用 trigger 時寫入。殘留測試 schema（`test_d936ce757e`、`test_7186fe9a05`）來源不明，不刪。
- 主機共用：RTX 4060 8GB、RAM 32GB；重工作（全套 pytest、start.bat）前先查資源並取 heavy.lock，跑完即放；不動其他專案的容器與行程。
- 磁碟：C 系統用、專案在 D、F 是 SSD（`F:\SD\models` 唯讀）。
- 空品 repo `F:\git-air-quality-monitor` 另有子代理在 `claude/optimize-2027` 開發：只能 `git --no-optional-locks` 唯讀查詢。
- Open WebUI 檢查台 `D:\01_Workflow\local-ai-agent`：只讀檔與 git 唯讀查詢，不碰容器。
- 寫檔用 Write／Edit；PowerShell 的 `[IO.File]` 一律絕對路徑；Python 改檔用 `write_bytes` 保持 LF（Legion 有 LF 防護 hook 與 pre-commit）。
- 證據：`02_data/verify_<日期>.md`、`02_data/metrics.csv`；紀錄只追加。
- 前置依賴：`03_docs/portfolio.md` 由主控 session 建立；不存在時先做不依賴它的項目（1、2、5、6、8、9、10），並在 progress 標「等 portfolio.md」。

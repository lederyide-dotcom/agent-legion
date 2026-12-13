# spec：產品開發經理 agent 第一階段 — `legion pm` 看得清、記得住、算得出

版本：v0.3｜日期：2026-12-13｜作者：DavidY-tw（AI 草擬）｜repo：`D:\202611_agent-legion`
設計稿：`03_docs/design_pm_agent.md`（推薦方案 A＋：判斷放技能，邊界與帳放 Legion 程式）
本 spec 只涵蓋設計稿第 11 節的「階段一」。
版本紀錄：v0.1（0e007e7）→ v0.2 依 code-reviewer 必修 4 項與建議修正：晨報缺口警示改為排程啟用後才判斷、新表只追加的驗收改為交易內測試、補事件欄位與指標公式、新增 `legion pm report`、heavy.lock 路徑不寫死。v0.2（e91d1fa）→ v0.3 依複查修正：各子命令以 `--round` 自動入帳並新增 `rank` 事件、鎖事件可無輪次、`item_id` 一律 `<專案>/<編號>`、verify 一致性與等人時間細節。（2026-12-13 後續：實作時的技術決定——不採 psutil 改用 ctypes、時區固定 +08:00、portfolio 依主控該檔的格式約定解析、trigger 為 2 個擋 3 種操作；理由見 `02_data/verify_20261213.md`「與 spec 的差異」）

## 最終目標（為什麼做）
David 同時有多個專案（Legion、Open WebUI 工程文件問答檢查台、空品監測網頁），目前靠主控 session 臨場當總指揮推進。要把這個角色正式化成「產品開發經理 agent」：它只負責定下一步、拆解、派工、驗收、記錄、報告與請示，寫程式與審查交給專職子代理；David 只在權限邊界內的事被打擾，且打擾次數、等人時間、驗收品質都量得到。
成功樣貌（最終）：David 每週只收到少數幾次彙整好的請示；每個「完成」都有 PM 親自重跑的證據；額度用完或排程停擺時，下一份晨報的第一行就會說（推播目前送不出，D8；以晨報檔與手機文件庫為準）。

## 本次任務（第一階段）
在 Legion repo 內新增 `legion pm` 子命令群與一張只追加的帳本表，加上晨報一節與 PM 技能草稿。**不呼叫任何模型、不自動派工、不新增排程。**

1. **`pm_events` 表**（Postgres，`src/legion/db.py` 的 DDL）
   - 欄位：`id BIGSERIAL`、`ts TIMESTAMPTZ DEFAULT clock_timestamp()`、`round_id TEXT`、`kind TEXT NOT NULL`、`project TEXT`、`item_id TEXT`、`detail JSONB NOT NULL DEFAULT '{}'`。
   - CHECK 約束：`round_id` 只有 `lock_*` 事件可為空（子代理取放鎖時不一定知道輪次），非空時必須符合 `^[A-Za-z0-9_-]+$`（會用在報告檔名）；`item_id` 非空時必須符合 `^[A-Za-z0-9_-]+/.+$`（`<專案代號>/<編號>`，避免不同專案同編號被算成同一項），且 `project` 等於斜線前的代號。專案代號以 portfolio.md 為準；不是英數時由解析器轉成英數代號並把對照寫進 `portfolio_contract_gap.md`。跨專案或 PM 自己的請示用保留代號 `pm`（例：`pm/P-1`）。
   - `kind` 以 **CHECK 約束**限定：`round_start`、`round_end`、`snapshot`、`rank`、`resources`、`lock_acquire`、`lock_release`、`lock_steal`、`dispatch`、`verify`、`review`、`close`、`ask`、`answer`、`guard`。
   - 只追加：trigger 擋 UPDATE／DELETE／TRUNCATE（沿用 `task_events`、`facts` 的做法）。
2. **`legion pm log <kind> [--round <id>，非 lock_* 事件必填] [--item <專案>/<編號>] (--detail <json> | --detail-file <path>)`**：入帳；`project` 由 `--item` 斜線前的代號自動填入；依下方「事件欄位與指標公式」檢查必要欄位與格式，不符 exit 2、不寫入。大的 JSON 用 `--detail-file`（Windows 命令列長度有上限）。
   - 共通規則：`snapshot`、`rank`、`resources`、`guard` 四個子命令都接 `--round <id>`；給了就把自己的 JSON 輸出直接寫進 `pm_events`（kind 同名），不經命令列傳 JSON。
3. **`legion pm snapshot [--round <id>] [--out <path>]`**：讀 portfolio.md（路徑：環境變數 `LEGION_PORTFOLIO`，未設定時用 `<程式根目錄>/03_docs/portfolio.md`）＋每個專案的新鮮度訊號（`03_docs/spec.md` 未勾驗收數、最新 `02_data/verify_*.md` 日期、`progress.md` 最後 commit 時間、git 分支／HEAD／是否有未提交變更／領先預設分支數——有 `main` 用 `main`，否則 `master`，都沒有記 `null`）＋ Legion DB（WAIT_HUMAN、近 36 小時 HALT）＋ `pm_events`（上一輪時間與距今小時數、未關閉 dispatch、未回覆 ask 數與最久天數）。輸出 JSON。
   - git 一律 `git --no-optional-locks -C <絕對路徑>`，不得改到任何 repo 的 `.git/index`。
   - portfolio.md 缺專案代號或 repo 絕對路徑 → exit 2 並說明缺什麼；其他欄位缺 → 標 `missing`，依設計稿 2.3 的預設處理，不猜值（停滯天數缺「最後更新日期」時改用 repo 最後 commit 時間並標 `stale_source=repo`）。
4. **`legion pm rank [--round <id>] [--snapshot <path>]`**（未給 `--snapshot` 時用同一輪最近一筆 `snapshot` 事件）：排出兩份清單——`ai_next`（AI 可做的項目，依序）與 `asks`（等 David 的項目，彙整用）。排序：①有期限者在前、期限近者先 → ②等人項目先進 `asks` → ③投入少、效益大者先（S／M／L 對 H／M／L）→ 同層停滯天數長者先 → 編號小者先。每項附非空的「排在這裡的理由」。
5. **`legion pm resources [--round <id>]`**：GPU（`nvidia-smi`，沒有就 `null`、不報錯）、RAM、CPU（`psutil`，鎖版本補進 `pyproject.toml` 與 `requirements.lock`）、各磁碟剩餘；依設計稿 6.3 門檻輸出 `heavy_ok`、`gpu_ok` 與不通過原因。
6. **`legion pm lock acquire|release|status [--round <id>]`**：鎖檔路徑**只**從環境變數 `LEGION_HEAVY_LOCK` 讀，程式內不寫預設、未設定 exit 2。原子建立（`O_CREAT|O_EXCL`）、JSON 內容（owner、project、task、pid、acquired_at、ttl_min）、非 JSON 內容視為有人持鎖（年齡用修改時間）、過期不自動搶（`--steal-stale` 才搶並入帳 `lock_steal`）、只有 `--owner` 相同者能 release。acquire／release／steal 都入帳（有 `--round` 就帶上，沒有則 `round_id` 為空）。DB 無法連線時：取鎖若已建立鎖檔但入帳失敗，先刪掉剛建立的鎖檔再 exit 非 0（不留下無人釋放的鎖）；放鎖照常刪檔、入帳失敗只警告並 exit 0。
7. **`legion pm guard --record|--check --round <id> [--expect <代號>:<分支>]`**：record 記下 portfolio 內每個 repo 的 HEAD、目前分支、`git status --porcelain` 雜湊；check 比對並列出變更的 repo（`--expect` 標出本輪預期會變的）；結果入帳 `guard`。
8. **`legion pm metrics --week <YYYY-Www> [--append-metrics]`**：依下方公式算五項指標；`--append-metrics` 時追加到 `02_data/metrics.csv`（既有欄位 date、commit、metric、value、command）。
9. **`legion pm report --round <id>`**：只讀該輪的 `pm_events`（snapshot、rank、resources、guard、dispatch／verify／review／close／ask 事件），整理成輪次報告，寫到 `<vault>/AI/reports/pm-<YYYY-MM-DD>-<HHMMSS>-<round_id>.md`（`<vault>` 依既有 `LEGION_VAULT`）；該輪缺 snapshot 或 rank 事件時 exit 2。
10. **晨報**：在 `brief.build()`（非同步、可查 DB）查好 `pm_events` 後傳入，晨報 JSON 加 `pm` 區塊（上次輪次距今小時數、未回覆請示數與最久天數、heavy.lock 狀態）；`render()` 加一節。`headline()` 只在下列情況加字，其餘情況與現在逐字相同：
    - 設了環境變數 `LEGION_PM_EXPECTED_INTERVAL_H`（第二階段排程啟用時才設），且距上次輪次超過該值；或
    - 有請示超過 3 天未回覆。
11. **PM 技能草稿**：`03_docs/skills/pm-manager-tw/SKILL.md`，9 個章節：定位、每輪流程、派工說明範本、核對規則、權限邊界、模型分工、資源規則、請示格式、交接。派工與隔離環境以節名引用 `dev-orchestrator-tw`，不複製其內容。**只寫檔，不安裝、不上傳**（P-2）。
12. **README 與設定範例**：README 補 `legion pm` 子命令、「主要變數表」加 `LEGION_PORTFOLIO`、`LEGION_HEAVY_LOCK`、`LEGION_PM_EXPECTED_INTERVAL_H`（同時加進 `.env.example`，值用註解範例；`LEGION_HEAVY_LOCK` 用通用佔位路徑，不放真實暫存資料夾路徑）、「專案結構」加 `pm.py`、「安全邊界」與只追加說明加 `pm_events`。
13. **一次真實唯讀試跑**：在主 checkout `D:\202611_agent-legion` 或設好 `LEGION_PORTFOLIO`、`LEGION_VAULT` 指向主 checkout 後，以同一個 `--round` 依序執行 `legion pm log round_start` → `guard --record` → `snapshot` → `rank` → `resources` → `guard --check` → `log round_end` → `report`。

### 事件欄位與指標公式

| kind | 必要欄位（`--item`／`detail`） | 說明 |
|---|---|---|
| `round_start`／`round_end` | — | 心跳 |
| `dispatch` | `--item`；`detail.model`、`detail.repo`（絕對路徑） | 可帶 `tokens`、`duration_s`、`cost_usd`。以下所有 `--item` 都是 `<專案代號>/<編號>` |
| `verify` | `--item`；`detail.claimed_pass`（布林）、`detail.result`（`pass`／`fail`）、`detail.overturned`（布林）、`detail.rerun_cmd` | 一致性：`claimed_pass=false` 時 `overturned` 必須為假；`claimed_pass=true` 且 `result=fail` 時 `overturned` 必須為真；`claimed_pass=true` 且 `result=pass` 時 `overturned` 可真可假（數值與回報差超過 5% 記為真，見設計稿 3.3）；可帶用量欄位 |
| `review` | `--item`；`detail.must_fix`（整數 ≥0）、`detail.reviewer_session` | 可帶用量欄位 |
| `close` | `--item`；`detail.outcome`（`done`／`dropped`） | |
| `ask` | `--item`（請示項編號，即 `ask_item_id`）；`detail.options`（非空陣列）、`detail.recommend` | 可帶 `legion_task_ids`（請示涵蓋的 Legion WAIT_HUMAN 任務） |
| `answer` | `--item`（對應的 `ask_item_id`）；`detail.choice`、`detail.answered_at`（ISO 時間，David 實際回覆時間） | 對應的 `ask` 不存在或 `answered_at` 早於該 ask 最早一筆的 `ts` → exit 2 |
| `lock_acquire`／`lock_release`／`lock_steal` | `detail.owner`、`detail.path`；`round_id` 可空 | `lock_steal` 另需 `detail.previous`（原內容） |
| `snapshot`／`rank`／`resources`／`guard` | `detail` 為該指令的 JSON 輸出 | 由各子命令 `--round` 自動寫入，不必手動 log |

時間：台北時區，週＝ISO 週，週界＝週一 00:00 至下週一 00:00（不含）。以下「項目」一律以 `item_id`（已含專案代號）分組。

| 指標 | 公式 |
|---|---|
| 打擾次數 | `count(distinct round_id) where kind='ask' and ts in 週` ＋ `count(task_events) where kind='human_touch' and ts in 週 and task_id not in (該週 ask 的 legion_task_ids 聯集)`；另輸出「請示項數」＝該週 `ask` 筆數 |
| 一次通過比例 | 分母 D＝該週有 `close(outcome=done)` 的 `item_id` 集合（`dropped` 不算入，另輸出「放棄項數」）；分子＝D 中「最早一筆 `verify.result='pass'` 且最早一筆 `review.must_fix=0`」者；沒有 `review` 者不算通過；D 為空時輸出空值（不是 0） |
| 推翻比例 | 分母＝該週 `verify` 中 `claimed_pass=true` 的筆數；分子＝其中 `overturned=true` 的筆數；分母 0 時輸出空值 |
| 等人平均時間 | 取 `answered_at` 落在該週的請示：`avg(answer.answered_at − 最早一筆 ask.ts)`（小時，以 `ask_item_id` 配對；同一項多筆 answer 取 `answered_at` 最早者）；另輸出「截至週界終點仍未回覆的 ask 數」（以 `answered_at` 判斷）與其中最久天數 |
| 每個驗收項花費 | 項目歸到其 `close` 所在週；對每個 `item_id` 加總所有 `dispatch`／`verify`／`review` 的 `tokens`、`duration_s`、`cost_usd`；某項目的某欄若所有事件都缺值，該項不計入那一欄的中位數與最大值（避免訂閱制子代理沒有美元而把中位數拉成 0），另輸出各欄「缺值項數」；輸出三者各自的中位數與最大值，及「該週有 dispatch 但截至週界終點未 close 的項數」 |

## 不在範圍內
- 呼叫任何模型、自動派工、投遞 `legion idea`（第三階段）。
- 新增或修改排程（`C:\Users\User\.claude\scheduled-tasks\` 一律不動；P-1）；設定 `LEGION_PM_EXPECTED_INTERVAL_H` 的實際值。
- 安裝或上傳技能（P-2）；額度外通知（P-3）。
- 修改 `03_docs/portfolio.md`、`dev-orchestrator-tw` 技能（主控 session 負責）；搬移 heavy.lock 位置（跨代理約定）。
- 修改 Legion 既有狀態機、`tasks`／`task_events`／`facts` 的欄位與狀態清單。
- 寫入 Legion 以外的任何 repo；對其他專案只有唯讀。
- 在本 spec 的實作分支改 `03_docs/inbox.md`。P-1～P-3 待掌舵列與本階段 A 項，於「本設計分支合併進 main」的同一個 commit 登記（只加待決列，不加 E-Dn；David 決定時再依 D22 補 E-Dn）。

## 驗收標準（必須能自動驗證）
- [ ] **帳本只追加（測試 schema）**：pytest 驗證先 INSERT 一筆後，UPDATE、DELETE、TRUNCATE 都被 trigger 擋下；直接 SQL INSERT 不在清單內的 `kind`、非 `lock_*` 事件 `round_id` 為空、`round_id` 含 `:` 或 `/`、`item_id` 不含斜線、`project` 與 `item_id` 代號不符，都被 CHECK 擋下。
- [ ] **帳本只追加（正式庫）**：`legion init-db` 套用後，查 `pg_trigger` 確認 `pm_events` 的三個 trigger 都存在且啟用；在**單一交易內** INSERT 一筆 → UPDATE、DELETE、TRUNCATE 各自（用 SAVEPOINT）報錯 → ROLLBACK；交易前後 `pm_events` 筆數相同（本條在真實試跑前驗，預期為 0）。`task_events`、`facts` 筆數套用前後不變。結果寫 `02_data/verify_<日期>.md`。
- [ ] **入帳欄位檢查**：pytest 依「事件欄位與指標公式」表逐 kind 列案例：缺任一必要欄位 → exit 2 且筆數不變；verify 兩條必須成立的一致性規則各一個違反案例 → exit 2；answer 找不到 ask 或 `answered_at` 早於 ask → exit 2；`--detail-file` 與 `--detail` 結果相同；完整 → exit 0 且讀回內容相同。
- [ ] **快照解析**：pytest 用暫存 git repo（含一個預設分支為 `master` 的）與 fixture portfolio.md 驗證：專案數、每專案分支／HEAD／dirty／verify 日期／領先數正確；缺 repo 路徑 → exit 2；缺期限等欄位 → 標 `missing` 且用預設值；缺最後更新日期 → `stale_source=repo`。
- [ ] **自動入帳**：pytest 驗證 snapshot、rank、resources、guard 帶 `--round` 時各寫入一筆同名事件且 `detail` 等於該指令的 JSON 輸出；lock 不帶 `--round` 時事件 `round_id` 為空。
- [ ] **快照唯讀**：pytest 驗證 snapshot 前後，fixture repo 的 `.git/index` 雜湊與修改時間不變、`git status --porcelain` 相同。
- [ ] **排序規則**：pytest 表列至少 8 個案例（有期限 vs 無期限、期限遠近、等人項目、S/H vs L/L、同層停滯天數、同分比編號）逐一比對 `ai_next` 與 `asks` 的順序，且每項理由非空。
- [ ] **鎖正確**：pytest 驗證：20 個並行行程同時 acquire 恰好 1 個成功；非 JSON 內容視為持鎖；過期不搶、`--steal-stale` 才搶且產生 `lock_steal` 事件；非持有者 release 失敗且檔案仍在；未設 `LEGION_HEAVY_LOCK` → exit 2。DB 不可用時取鎖失敗且不留鎖檔、放鎖仍刪檔。全部只用暫存路徑。
- [ ] **資源檢查**：pytest 以替身驗證：沒有 `nvidia-smi` 時 `gpu=null` 且 exit 0；RAM 可用低於門檻時 `heavy_ok=false` 並附原因。實機跑一次 `legion pm resources`，輸出貼進 verify。`pip check` 通過、`requirements.lock` 含鎖定版本的 psutil。
- [ ] **guard**：pytest 用 2 個暫存 repo：一個在 `--expect` 的分支 commit、另一個新增未追蹤檔 → check 只把後者列為「非預期變更」。
- [ ] **指標可算**：pytest 用 fixture 事件（含跨週與台北時區週界、未回覆請示、同一項多次 verify、推翻案例、沒有 review 的項目、空分母、與 Legion `human_touch` 重疊的請示、兩個專案同編號（如 `legion/A1` 與 `owui/A1`）、`dropped` 項目、只有部分項目有美元、同一項多筆 answer）驗證五項指標等於手算值（手算過程寫在測試註解）；`--append-metrics` 追加的列欄位與 `metrics.csv` 表頭相同。
- [ ] **輪次報告**：pytest 驗證 `legion pm report` 產出的檔案在 `<vault>/AI/reports/` 下、檔名符合 `pm-YYYY-MM-DD-HHMMSS-<round_id>.md`、含每個專案一節、該輪排序（取自 `rank` 事件）與請示清單；該輪缺 rank 事件 → exit 2；`legion vault-json` 的輸出包含這份報告。
- [ ] **晨報**：pytest 驗證：①`pm` 區塊欄位存在；②**有輪次紀錄且距今超過 26 小時、但未設 `LEGION_PM_EXPECTED_INTERVAL_H`、且無超過 3 天的請示時，`headline()` 與改動前逐字相同**；③設了該變數且超過時，headline 含缺口小時數；④有請示超過 3 天時，headline 含最久天數。
- [ ] **技能草稿完整**：pytest 驗證 `03_docs/skills/pm-manager-tw/SKILL.md` 有第 11 項列的 9 個章節標題、含權限邊界六類關鍵字（花錢、刪除、對外發布、系統管理員、密碼與 key、專業領域判斷）、以節名引用 dev-orchestrator-tw。
- [ ] **README 同步**：`tests/test_readme_coverage.py` 通過（含新子命令與三個新環境變數，README 與 `.env.example` 都有）；`legion docs --check` 通過。
- [ ] **全套測試**：`.venv\Scripts\python.exe -m pytest -q` 全部通過（取 heavy.lock 後執行，資源與鎖時間記入 verify）。
- [ ] **真實唯讀試跑**：第 13 項每個指令 exit 0；`legion pm report` 產出的報告存在且列出 portfolio 內所有專案；`guard --check` 顯示 Open WebUI 檢查台與空品網頁兩個 repo 的 HEAD 與 porcelain 雜湊前後相同。若有不同，報告必須佐證是試跑期間其他代理造成——新 commit 以 `git log`／`git reflog` 的時間與分支（例如空品 repo `claude/optimize-2027`）、未追蹤或修改的檔案以檔案修改時間與所在分支——並標「外部變更」；無法佐證即不通過。結果寫 `02_data/pm_readonly_check.txt`。
- [ ] **獨立審查**：code-reviewer 子代理（新 context）審查本階段 diff，必修清零；審查與修正紀錄寫入 verify。

## 可以自行決定
- 子命令與參數名稱細節、模組切分（例如 `src/legion/pm.py` 或 `pm/` 套件）、JSON 欄位命名（「事件欄位與指標公式」表的必要欄位語意不可少）。
- portfolio.md 解析器的寫法（先讀主控 session 實際產出的檔案再決定）；與設計稿 2.3 不符的差異寫進 `02_data/pm/portfolio_contract_gap.md`。
- 資源門檻的確切數值（設計稿 6.3 為預設，依實測調整並寫理由）。
- 投入／效益的計分方式（只要排序規則的層級順序不變）。
- 輪次報告與晨報 `pm` 一節的版面。
- 測試用替身與 fixture 的設計。
- psutil 的鎖定版本（PyPI 官方、安全安裝政策「自動」級，寫入安裝清冊）。
- 是否另開分支或 worktree（建議 `claude/pm-phase1`），完成後依 Legion inbox 分工原則合併已驗證的分支。

## 必須停下來問我
（沿用全域 CLAUDE.md「推理與自主程度」與 Legion spec「必須停下來問我」）
- 新增或修改任何排程、Windows 工作排程器項目（P-1、P-3）。
- 安裝或上傳技能、MCP、plugin、hook（P-2）。
- 修改 Legion 既有表的欄位、狀態清單，或放寬任何風險規則與熔斷。
- 寫入 Legion repo 以外的路徑。例外：`LEGION_HEAVY_LOCK` 指向的鎖檔（只在取放鎖時）、pytest 與 scratchpad 的暫存目錄。Open WebUI 檢查台、空品網頁的 repo 一律唯讀。
- 刪除任何資料、分支、worktree，或改寫 `pm_events`／`facts`／`task_events` 既有內容（正式庫套用 trigger 屬新增，不在此限；正式庫測試必須在交易內並 ROLLBACK）。
- 對外發布：push main、更新公開網站。
- 讀取 `.env`、金鑰、憑證；新增付費服務。
- 真實試跑時發現其他 repo 被改動且無法佐證來源。

## 環境與限制
- Windows 11 原生；Python 用 Legion 的 `.venv\Scripts\python.exe`；PowerShell 以 5.1 相容寫法為準。
- DB：`legion-db`（Docker，`127.0.0.1:55432`）；測試一律用獨立測試 schema，正式庫只在套用 trigger 時寫入。殘留測試 schema（`test_d936ce757e`、`test_7186fe9a05`）來源不明，不刪。
- Legion 的 vault、02_data 以程式所在根目錄為準（`config.py`）：在 worktree 開發時，真實試跑要設 `LEGION_PORTFOLIO`、`LEGION_VAULT` 指向主 checkout，否則讀不到 portfolio、報告也不會被每小時發布帶上手機。
- 主機共用：RTX 4060 8GB、RAM 32GB；重工作（全套 pytest、start.bat）前先查資源並取 heavy.lock（目前 `C:\Users\User\AppData\Local\Temp\claude\s\618788463740\scratchpad\heavy.lock`，以環境變數傳入），跑完即放；不動其他專案的容器與行程。
- 磁碟：C 系統用、專案在 D、F 是 SSD（`F:\SD\models` 唯讀）。
- 空品 repo `F:\git-air-quality-monitor` 另有子代理在 `claude/optimize-2027` 開發：只能 `git --no-optional-locks` 唯讀查詢。
- Open WebUI 檢查台 `D:\01_Workflow\local-ai-agent`：只讀檔與 git 唯讀查詢，不碰容器。
- 推播目前送不出（D8）：晨報的提醒以晨報檔與手機文件庫為準。
- 寫檔用 Write／Edit；PowerShell 的 `[IO.File]` 一律絕對路徑；Python 改檔用 `write_bytes` 保持 LF（Legion 有 LF 防護 hook 與 pre-commit）。
- 證據：`02_data/verify_<日期>.md`、`02_data/metrics.csv`；紀錄只追加。
- 前置依賴：`03_docs/portfolio.md` 由主控 session 建立；不存在時先做不依賴它的部分（1、2、5、6、8、9、10、11、12，以及 3、4、7 用 fixture 的測試），並在 progress 標「等 portfolio.md」。

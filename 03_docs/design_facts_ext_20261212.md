# 設計稿：事實帳延伸（task_events 回填、決策「當時預期」）

- 日期：2026-12-12　作者：DavidY-tw（Claude Code 起草）　狀態：**草稿，待 David 決定**（選項窗「先出設計稿再決定」）
- 前提：D21 事實帳已上線（`src/legion/facts.py`、DB `facts` 表只追加、`legion facts --sync`、晨報每天追加）。證據：`02_data/verify_20261202.md`（含第 8 節）、`03_docs/progress.md` 2026-12-02 與 2026-12-12 段、`03_docs/inbox.md` D21／A24／A25
- 試跑：只在臨時容器 `legion-design-tmp`（127.0.0.1:55499，用完即刪）。正式 legion-db 只做唯讀查詢與 `pg_dump --data-only`（讀），**沒有寫入 facts、沒有改 schema、沒有改 inbox.md**。數據檔 `02_data/design_facts_ext_dryrun_20261212.json`，腳本 `scripts/design_facts_ext_dryrun.py`（設計用）

---

## 0. 一句話推薦

**方案乙**：task_events 以「原樣 1:1」寫成新 source `taskev-v1`（只用 assert，不改 facts 的 CHECK），狀態投影留在程式裡算、不另外入帳；寫入前要 dry-run 雜湊兩段式確認，並新增只追加的 `fact_sources` 登記表處理作廢；「當時預期」放 inbox 新節「決策預期對照」（不動既有表格），舊決策只從 git 裡當時的「建議」欄補記並標「事後補記」，查不到的標「當時未記」。

---

## 1. 現況（2026-12-12 當時可知）

| 項目 | 數值 | 來源 |
|---|---|---|
| 正式 `facts` | 169 筆，只有 source `inbox` | 唯讀查詢 legion-db |
| git 推導的 inbox 事實 | 170 筆（多 1 筆＝A25 補註，明日晨報會追加，屬正常） | 試跑 JSON `expectation.inbox_facts_now` |
| `task_events` | 232 筆、19 個任務、2026-11-11 12:28 ～ 2026-11-17 11:32（UTC）；11/17 之後無新事件 | 唯讀查詢 |
| 事件種類 | transition 167、created 19、followup_held 15、human_touch 7、followup_dropped 6、cleanup 5、steer_decision 3、mission 2、model_escalated 2、cancel_halted 2、notify 2、advisor_decision 1、clarify_answered 1 | 同上 |
| ts 與 id 同序 | 是（依 id 排序時 ts 0 次倒退） | 同上 |
| `task_events` 本身 | **沒有**只追加 trigger，可被 UPDATE／DELETE | `src/legion/db.py` DDL |

最後一列是回填的主要價值：任務歷史目前只存在一張可改可刪的表；寫進 facts 之後才有不可竄改的副本。

---

## 2. 延伸一：task_events 回填進 facts

### 2.1 目的

1. 任務狀態歷史有不可竄改的副本（task_events 可改刪，facts 不行）。
2. 「某時刻各任務在哪個狀態」能用同一套 asof 思路回放，和 inbox 帳放在同一條時間軸：例如任務實際 DONE 的時間 vs inbox 寫 ✅ 的時間，量得出「記帳延遲」。
3. 這會是第一份 **成立時間已知**（`valid_known=true`）的帳：狀態轉移本身就是那筆 DB 交易，成立＝寫入。

### 2.2 時間怎麼取

| 欄位 | 取值 | 理由 |
|---|---|---|
| `valid_from` | `task_events.ts`（系統產生的事件）；人類來源事件見下 | 轉移在同一交易內完成，事件時間即成立時間 |
| `valid_known` | 系統事件 `true`；人類來源事件建議 `false`（決定點 D-3） | human_touch、steer_decision、clarify_answered、advisor_decision 共 12 筆記的是「系統何時收到」，人真正做決定的時間可能更早，不知道就標未知 |
| `recorded_at` | `task_events.ts` | 系統當下就記下了（不是回填那天才得知） |
| `ingested_at` | 回填當天（DB 預設 `clock_timestamp()`） | 三個時間分開，事後回填一眼可見 |
| `source_ref` | `task_events:<id>` | 可回查原列 |

注意：`ts` 是 `clock_timestamp()`，在交易內 INSERT 時取，比 commit 早幾毫秒；排序以 id 為主、ts 為輔（現有資料兩者同序）。

### 2.3 資料定義：三個方案

| | 方案 A：狀態投影 | 方案 B：事件原樣 1:1（推薦） | 方案 C：A＋B 都寫 |
|---|---|---|---|
| source | `taskstate-v1` | `taskev-v1` | 兩個 |
| key | 任務編號（`T-0006`） | `任務編號#事件id`（`T-0006#4`） | 各自 |
| 事實種類 | created→`assert`、transition→`revise`；其他 46 筆不入帳 | 每筆都是 `assert`；沒有 revise／move／retract | 各自 |
| supersedes | 同任務前一筆 | 一律 NULL（每筆事件是獨立主體） | 各自 |
| body | `{state, from, event_id}` | `{task_id, event_id, kind, from_state, to_state, detail}` | 各自 |
| 試跑筆數 | 186（assert 19＋revise 167） | 232（assert 232） | 418 |
| 會丟資訊嗎 | 會（46 筆非轉移事件、所有 detail） | 不會 | 不會 |
| 定義錯的風險 | 高：投影規則（哪些事件算、body 放什麼）就是定義，日後想改只能另開 source | 低：只是搬運，幾乎沒有可以定義錯的地方 | 兩份都要維護 |
| 與既有 kind 的關係 | 沿用 assert／revise，語意和 inbox 帳一致（同一主體的版本） | 只用 assert；事件本來就不會被「改寫」 | |
| 需要改 schema 嗎 | 否 | 否（kind、`valid_known = (valid_from IS NOT NULL)` 都符合） | 否 |

推薦 B 的理由：寫進去就撤不回，所以入帳的定義越少越好。B 是原樣搬運，A 的狀態投影可以隨時從 B 用程式推導（試跑已證明推導結果和 `tasks` 表 19/19 相符），不需要把投影規則也寫死在不可逆的帳裡。投影規則以後想改，改程式就好，不必另開 source。

### 2.4 增量同步（回填之後的每日追加）

- 高水位：source 內最大的 `event_id`；只取 `id > 高水位` 的事件。
- 前綴核對（沿用 `sync_facts` 的做法）：既有每一筆都要和 task_events 現況逐欄相同才追加，不同就停下、什麼都不寫（task_events 被改或刪會被抓到）。
- 晚到的事件：BIGSERIAL 在 INSERT 時取號、commit 才可見，理論上小 id 可能比大 id 晚出現。對策：只收 `ts < now() - 5 分鐘` 的事件；若發現 `id < 高水位` 卻不在帳內，視同分歧停下。目前 tick 有 advisory lock、同時只一個 runner，實務上不會發生，但要有測試。
- 鎖：沿用 `pg_advisory_xact_lock(schema＋source)`。

### 2.5 source 命名保留（現有程式的缺口）

`legion facts --sync --source <名稱>` 目前接受任何合法名稱，寫入的是 **inbox** 事實。若有人在回填前先打了 `--source taskev-v1`，那個名稱會被 inbox 事實永久佔走。實作時要先加：inbox 事實只能寫 `inbox` 或 `inbox-*`；`taskev-*`、`taskstate-*` 保留給 task_events。

### 2.6 寫進正式帳前的防呆

1. **dry-run**（預設）：印出筆數、各種類筆數、canonical JSON 的 sha256、前後各 5 筆示例、A 投影 vs `tasks.state`／`tasks.step` 的核對結果；同一份輸入重跑雜湊必須相同。
2. **兩段式確認**：正式寫入要帶 `--confirm <dry-run 雜湊前 12 碼>`；寫入前重算雜湊，不符就拒絕（確保寫進去的就是審過的那份）。
3. **先寫暫存**：同版程式先寫臨時容器（或測試 schema）一次，讀回雜湊相同、UPDATE 被 trigger 擋下，才寫正式。
4. **寫入後**：從 DB 讀回整份重算雜湊、筆數，寫進 `02_data/verify_YYYYMMDD.md`。
5. 單一交易：全部寫入或全部不寫。

### 2.7 萬一定義錯了

facts 不能 UPDATE／DELETE，只能：

1. 另開 source（`taskev-v2`），從 task_events 重新推導；舊的 `taskev-v1` 原樣保留可對照。
2. 標註作廢，兩種做法（決定點 D-4）：
   - **新增只追加的 `fact_sources` 表**（推薦）：欄位 `source, event('define'|'retire'), definition(JSONB：程式版本 commit、規則摘要), reason, superseded_by, at`，同樣用 trigger 擋改刪。晨報、時光回放只讀最新一筆不是 retire 的 source。改 schema，但只新增表、不動 facts。
   - 只在文件記（`03_docs/facts_sources.md`）：不改 schema，但讀取端不知道哪份作廢，要靠人記得。
3. 不用 `DROP SCHEMA`（唯一能真正刪掉的方法，等於整套重建，不列入選項）。

### 2.8 detail 文字的去留（決定點 D-2）

detail 裡有規格審查意見、標題、vault 路徑等自由文字（示例第 4 筆）。入帳後**永久不能刪**。

- 原樣入帳（推薦）：資料和 task_events 在同一個 DB、同一份暴露面，不增加風險；不存的話，task_events 一被改刪，證據就沒了。
- 只存 `detail_sha256`：日後能證明 detail 有沒有被改，但內容本身仍只在可刪的表。
- 只存非文字欄位：最少，但 B 就不再是「原樣」，又回到要定義取捨。

若日後時光回放要顯示 detail，沿用現有 `redact_text` 遮罩。

### 2.9 影響

| 對象 | 方案 B 的影響 |
|---|---|
| facts schema | 無（若選 D-4 A，只新增 `fact_sources` 表） |
| 既有測試（`tests/test_facts.py` 28 項） | 不受影響：source `inbox` 的推導與同步不變 |
| 新測試 | 原樣搬運 232 筆雜湊穩定、投影＝`tasks.state`、增量只追加、task_events 被改時停下、晚到 id、保留名稱擋下、`--confirm` 雜湊不符拒絕 |
| 晨報 | 多一行「任務事件帳 +N」；失敗照 `facts_error` 的方式隔離，不擋晨報 |
| 文件庫時光回放 | 第一步不動。第二步可加「任務狀態」一條軌道；vault.json 已約 39 萬字，detail 全帶會再變大（大小未量測） |

---

## 3. 延伸二：決策事實加「當時預期」

### 3.1 目的

決策回顧時把「當時預期會怎樣」和「後來實際怎樣」並排，避免後見之明改寫當初的判斷。事實帳能**自動證明**預期是不是在結果之前寫下：比較預期那筆的 `recorded_at` 和該決策「執行結果」第一次有內容的 `recorded_at`。

### 3.2 現況資料（只讀 git）

- 「已決定」表 20 個決策（D2～D21；D1 仍在「待掌舵」）。
- 其中 **12 個**在進「已決定」之前，曾在「待掌舵」表的「建議」欄留下文字，且記下時間早於第一次有執行結果（例：D11 建議 2026-11-14 16:44 記下、16:56 才有結果）。這是 git 裡**當時可知**的內容。
- **8 個**（D13、D15～D21）直接寫進「已決定」，沒有當時的建議欄可取。
- 注意：「建議」是 Claude 當時的建議，不等於 David 的預期；補記時要寫明來源，不能冒充。

### 3.3 放在哪裡：三個做法

| | E1：「已決定」表加欄 | E2：新節「決策預期對照」（推薦） | E3：不改 inbox，從 facts 自動取「建議」 |
|---|---|---|---|
| 形式 | `\| # \| 決定 \| 當時預期 \| 執行結果 \| 證據 \|` | 新表 `\| # \| 決策 \| 當時預期 \| 記下日期 \|`，key `E-D21` | 報告裡用 asof 取該 D 最後一次的「建議」欄 |
| 試跑（在記憶體加一版） | 新增 21 筆：section 1＋revise 20，**20 筆全標換表（restructure）** | 新增 21 筆：section 1＋assert 20，換表 0 | 0 筆（不改檔） |
| 動到既有列嗎 | 每一列都多一格，時光回放會顯示 20 列「換表」 | 不動，純追加 | 不動 |
| 未來新決策 | 決定時同一個 commit 填預期 | 決定時同一個 commit 在新節加一列 | 無法記 David 自己的預期 |
| 符合「只追加」 | 勉強（加格不改原句，但每列都產生 revise） | 是 | 是 |

兩個試跑解析都 0 失敗；key `E-Dn` 不以 § 開頭、不重複，符合 `_row_key` 規則。

### 3.4 舊決策要不要補（決定點 D-5）

依時間脈絡規範分「當時可知」與「後來才知道」：

- 有當時建議的 12 個：填「事後補記（2026-12-12）：取自 `<commit 前 7 碼>` 當時『建議』欄：…」。內容是當時可知、寫入是事後，兩者都標出來。
- 其餘 8 個：填「（當時未記）」，**不**事後回想補寫（那會是後見之明）。
- 帳本身會證明這些都是事後：它們的 `recorded_at` 都晚於結果。

### 3.5 時間

- `recorded_at`＝寫進 inbox 的 commit 時間（沿用現有推導，不改程式）。
- `valid_from` 一律未知（預期是決定當下的想法，git 只知道何時寫下）。
- 新的報告欄位（建議加在 `legion facts` 報告）：`expectation_before_outcome`＝預期 recorded_at ≤ 結果首次 recorded_at 的筆數，事後補記的自然歸到「事後」。

### 3.6 影響

| 對象 | E2 的影響 |
|---|---|
| facts 程式／schema | 無（純新增一節，現有推導就能處理） |
| `test_real_inbox_history_roundtrips` | 仍應通過（每個新 commit 都逐版還原） |
| 晨報 | 改 inbox 的那天會追加約 21 筆 |
| 時光回放 | 多一張表，不需改頁面 |
| `/next` | 新表沒有「狀態」欄，`/next` 應略過（實作時要實測確認，**未驗證**） |
| inbox 規則 | 「規則」段加一句：決定時在「決策預期對照」同一個 commit 記下預期 |

---

## 4. 方案組合比較

| | 甲（保守） | **乙（推薦）** | 丙（全做） |
|---|---|---|---|
| task_events | 不入帳，只在程式內唯讀投影 | B：`taskev-v1` 原樣 232 筆 | A＋B：418 筆 |
| 作廢機制 | 不需要 | `fact_sources` 只追加表 | `fact_sources` |
| 當時預期 | E2＋E3 補記 | E2＋E3 補記 | E1 加欄 |
| 不可逆寫入量 | 約 21 筆（inbox 帳自然追加） | 232＋約 21 | 418＋約 21 |
| 得到什麼 | 預期對照；任務歷史仍可被改刪 | 任務歷史不可竄改＋成立時間已知的第一份帳＋預期對照 | 同乙，多一份可推導的投影 |
| 主要風險 | task_events 被改刪時沒有副本 | detail 文字永久留存（D-2） | 投影定義錯就要開 v2；20 列換表雜訊 |
| 工作量（估） | 小 | 中（同步＋防呆＋測試＋登記表） | 中偏大 |

---

## 5. 試跑結果（2026-12-12 16:55，臨時容器）

### 5.1 資源與隔離（重工作前）

- 16:5x 量測：GPU 4826／8188 MiB、使用率 0%；RAM 可用 7.7／32.5 GB；CPU 5%；C 槽可用 128.5 GB、D 槽 6714.7 GB。
- `heavy.lock` 不存在 → 16:55:27 寫入「Legion-design … 臨時 Postgres 容器試跑 task_events 回填」，16:56:03 刪除。
- 臨時容器：`postgres:16.6`、名稱 `legion-design-tmp`、`127.0.0.1:55499`、`--memory 512m`、`--rm`；用 `Store.init_schema` 建同版 schema，再從正式庫 `pg_dump --data-only -t legion.tasks -t legion.task_events` 灌入（19／232 筆）。試跑後 `docker stop` 刪除，匿名 volume 一併 destroy。腳本對埠 55432 一律拒絕。
- 正式 legion-db 試跑後複查：facts 仍只有 `inbox` 169 筆、task_events 232 筆。
- **觀察（非本工作造成）**：docker events 顯示 legion-db 在 16:54:30 被 stop／start 一次（Restarts=0、未 OOM），早於本工作的第一個容器操作（16:55:27）。對照 `02_data/verify_20261212.md`「追加：#1 DB 冷啟動重測」，這是主控 session 的 spec #1 冷啟動重測（08:54 UTC，6.7 秒 healthy）。本工作沒有對 legion-db 下任何 stop／restart；`pg_dump` 在它恢復之後才執行。

### 5.2 數字

| 項目 | 結果 |
|---|---|
| 方案 A | 186 筆（assert 19、revise 167），略過 46 筆非轉移事件；sha256 `e6fc0b50c6dc…`，重跑相同 |
| A 的獨立核對 | 投影最後狀態＝`tasks.state` 19/19；每任務 revise 數＝`tasks.step` 19/19 |
| 方案 B | 232 筆（assert 232）；sha256 `4f5208e5b920…`，重跑相同 |
| 寫進臨時 DB | A 186／B 232 筆全部被 CHECK 接受；讀回筆數與雜湊相同；UPDATE 被 trigger 擋下（「facts 只追加：不允許 UPDATE」） |
| 預期欄模擬 E1／E2 | 各新增 21 筆；E1 換表 +20、E2 換表 0；解析失敗 0 |

說明：試跑時 B 的 `valid_known` 一律 `true`；若 D-3 選 A，12 筆人類來源事件改為 `false`、`valid_from` 為 NULL，筆數不變、雜湊會不同。

### 5.3 方案 B 示例 5 筆（detail 超過 80 字截斷）

| seq | key | kind | body 摘要 | recorded_at＝valid_from（UTC） | source_ref |
|---|---|---|---|---|---|
| 0 | T-0006#1 | assert | created → INBOX，detail `{"title": "實戰 A：PipeAI_wmt 架構與測試缺口健檢"}` | 2026-11-11 12:28:38.030528 | task_events:1 |
| 1 | T-0006#2 | assert | transition INBOX → PLAN，detail `{}` | 2026-11-11 12:28:38.052540 | task_events:2 |
| 2 | T-0006#3 | assert | transition PLAN → SPEC_REVIEW，detail `{"risk": "high"}` | 2026-11-11 12:29:18.438261 | task_events:3 |
| 3 | T-0006#4 | assert | transition SPEC_REVIEW → PLAN，detail `{"findings": ["矛盾：目標寫「報告以文字產出（不寫檔）」，但驗收指令…（截斷）` | 2026-11-11 12:29:33.744810 | task_events:4 |
| 4 | T-0006#5 | assert | transition PLAN → SPEC_REVIEW，detail `{"risk": "high"}` | 2026-11-11 12:30:09.820030 | task_events:5 |

方案 A 的 5 筆示例（同 5 個事件，key `T-0006`，assert→revise×4，supersedes 0→1→2→3）見 JSON `plan_a.samples`。

### 5.4 未驗證

- `/next` 遇到沒有「狀態」欄的新節會不會略過。
- B 的 detail 全帶進時光回放後 vault.json 增加多少。
- 增量同步、晚到 id、`--confirm`、保留名稱：只是設計，尚未實作與測試。

---

## 6. 需要 David 決定的點

| 代號 | 問題 | A | B | C |
|---|---|---|---|---|
| D-1 | 整體方案 | **乙（推薦）**：B 原樣入帳＋登記表＋E2 | 甲：只做預期欄，task_events 不入帳 | 丙：A＋B 都寫＋E1 加欄 |
| D-2 | task_events 的 detail 文字 | **原樣永久入帳（推薦）** | 只存 sha256 | 只存非文字欄位 |
| D-3 | 人類來源事件（12 筆）的成立時間 | **標未知 `valid_known=false`（推薦）** | 用 ts 當成立時間 | — |
| D-4 | 定義錯時的作廢標註 | **新增只追加 `fact_sources` 表（推薦）** | 只在文件記 | — |
| D-5 | 舊決策的「當時預期」 | **12 筆取當時建議欄、標事後補記；8 筆標當時未記（推薦）** | 20 筆全標當時未記 | 不列舊決策，只從下一個決策開始 |
| D-6 | 「當時預期」放哪 | **inbox 新節「決策預期對照」（推薦）** | 「已決定」表加欄 | 不改 inbox，只用 facts 取建議欄 |

回覆範例：`D-1 A、D-2 A、D-3 A、D-4 A、D-5 A、D-6 A`（全照推薦）。決定後再寫 spec 與實作；正式寫入前會先貼 dry-run 雜湊等確認。

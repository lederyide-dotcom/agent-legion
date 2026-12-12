# 設計稿：事實帳延伸（task_events 回填、決策「當時預期」）

- 日期：2026-12-12　作者：DavidY-tw（Claude Code 起草）　狀態：**草稿，待 David 決定**（選項窗「先出設計稿再決定」）
- 修訂：第 1 版 commit 216708c；第 2 版依 code-reviewer 審查修正（新增「task_events 自身加只追加 trigger」選項、detail 機密風險如實寫、決定點重整、試跑重跑）
- 前提：D21 事實帳已上線（`src/legion/facts.py`、DB `facts` 表只追加、`legion facts --sync`、晨報每天追加）。證據：`02_data/verify_20261202.md`（含第 8 節）、`03_docs/progress.md` 2026-12-02 與 2026-12-12 段、`03_docs/inbox.md` D21／A24／A25
- 試跑：只在臨時容器 `legion-design-tmp`（127.0.0.1:55499，用完即刪）。正式 legion-db 只做唯讀查詢與 `pg_dump --data-only`（讀），**沒有寫入 facts、沒有改 schema、沒有改 inbox.md**。數據 `02_data/design_facts_ext_dryrun_20261212.json`，腳本 `scripts/design_facts_ext_dryrun.py`（設計用；目標防護見 `tests/test_design_facts_dryrun.py`）

---

## 0. 一句話推薦

- **task_events（D-1）**：先替 `task_events` 本身加只追加 trigger（選項 B）。可撤回、不複製任何文字、不產生不可逆資料，就能讓任務歷史不能再被改刪；回填進 facts（選項 C）是它的加法：只要 trigger 沒被暫停或拔除，日後回填的內容和現在相同；延後的代價是這段期間沒有第二份副本可偵測竄改，而且 `ingested_at` 會是較晚的日期。
- **當時預期（D-5、D-6）**：放 inbox 新節「決策預期對照」（不動既有表格）；舊決策只從 git 裡當時的「建議」欄補記並標「事後補記」，查不到的標「當時未記」。

---

## 1. 現況（2026-12-12 當時可知）

| 項目 | 數值 | 來源 |
|---|---|---|
| 正式 `facts` | 169 筆，只有 source `inbox` | 唯讀查詢 legion-db |
| git 推導的 inbox 事實 | 170 筆（多 1 筆＝A25 補註，明日晨報會追加，屬正常） | 試跑 JSON `expectation.inbox_facts_now` |
| `task_events` | 232 筆、19 個任務、2026-11-11 12:28 ～ 2026-11-17 11:32（UTC）；11/17 之後無新事件 | 唯讀查詢 |
| 事件種類 | transition 167、created 19、followup_held 15、human_touch 7、followup_dropped 6、cleanup 5、steer_decision 3、mission 2、model_escalated 2、cancel_halted 2、notify 2、advisor_decision 1、clarify_answered 1 | 同上 |
| ts 與 id 同序 | 是（依 id 排序時 ts 0 次倒退） | 同上 |
| `task_events` 本身 | **沒有**只追加 trigger，可被 UPDATE／DELETE；程式碼中沒有任何 UPDATE／DELETE／TRUNCATE task_events（grep 0 筆） | `src/legion/db.py` |
| detail 內容 | 232 筆中機密字樣（token／password／secret／api key／bearer／sk-／ghp_）0 筆；Windows 路徑 5 筆（事件 id 4、8、40、68、204）；detail 合計 31,918 bytes（UTF-8 JSON，不轉義） | 試跑 `detail_scan` |

---

## 2. 延伸一：task_events

### 2.1 目的

1. 任務狀態歷史不能再被改刪（目前只存在一張可改可刪的表）。
2. 「某時刻各任務在哪個狀態」可以回放，並和 inbox 帳對照（任務實際 DONE vs inbox 寫 ✅ 的時間，量「記帳延遲」）。
3. 成立時間已知：狀態轉移本身就是那筆 DB 交易，成立＝寫入。

### 2.2 三個選項（D-1）

| | A：不做 | **B：task_events 加只追加 trigger（推薦）** | C：B＋回填進 facts（`taskev-v1`） |
|---|---|---|---|
| 做法 | 維持現狀 | 比照 facts：`BEFORE UPDATE OR DELETE` 與 `BEFORE TRUNCATE` trigger | B 之外，再把每筆事件原樣 1:1 寫成 facts（2.4 節） |
| 不可逆資料 | 無 | **無**（`DROP TRIGGER` 即可撤回） | 232 筆起，之後每日增量，永久 |
| 洩漏機密時能清除嗎 | 能 | 能：管理者在交易內暫停 trigger、刪改該列、恢復 trigger（留紀錄） | task_events 那份能清，**facts 那份不能** |
| 回放 | 只能讀可變的表 | asof 用 `task_events.ts` 在程式內算（試跑：從事件推導的狀態＝`tasks.state` 19/19） | 同 B，另可用 facts 的同一套讀取 |
| 第二份副本／竄改偵測 | 無 | 無：有人 `DROP TRIGGER` 後改資料再裝回，無從得知（facts 本身也有同樣弱點） | 有：兩份互相核對（前綴核對），task_events 被動過會被抓到 |
| 和 inbox 帳同一條時間軸 | 否 | 否：讀取端要另寫一段讀 task_events | 是：同一張 facts 表、同一個 `stored_facts` |
| `ingested_at` | — | 無（ts 就是記下時間，沒有「另外收進帳」這件事） | 有：看得出是事後回填 |
| schema 變更 | 無 | 加 1 個 function、2 個 trigger | 同 B；另視 D-4 加 `fact_sources` |
| 工作量（估） | 0 | 小：DDL＋測試（既有 444 項須全套重跑確認，**未驗證**） | 中：同步、防呆、機密掃描、登記表、測試 |

推薦 B 的理由：

- 目標 1（不能改刪）B 已達成；目標 2、3 B 也能用 ts 算出來。
- C 多得到的是「第二份副本」「同一條時間軸」「ingested_at」，代價是 detail 文字永久入帳（2.6 節），且 task_events 一被改就讓 `taskev-v1` 永久停住（2.5 節）——**這個停住風險正好要靠 B 先擋**，所以 C 本來就應該建在 B 上。
- 有 B 之後，只要 trigger 沒被暫停（例如 2.2 的清機密程序）或拔除，task_events 不會再變，C 晚做的內容和早做相同。延後的代價：這段期間沒有第二份副本，若有人拔 trigger 改資料，日後回填只會收到改過的版本；`ingested_at` 也會較晚。先做可撤回的 B，等真的需要同一條時間軸（例如時光回放加任務軌道）再決定 C。
- 若 David 重視「有人拔 trigger 也抓得到」的偵測力，選 C。

### 2.3 時間怎麼取（B、C 共用；C 會把它寫死）

| 欄位 | 取值 | 理由 |
|---|---|---|
| `valid_from` | `task_events.ts`；人類來源事件見 D-3 | 轉移在同一交易內完成，事件時間即成立時間 |
| `valid_known` | 系統事件 `true`；人類來源 12 筆中，`by` 為「claude（David 授權…）」的 2 筆是系統依授權自行動作，`true`；其餘 10 筆（`by` 為 David 7、User 2、無 by 1）記的是系統何時收到，人做決定的時間可能更早，建議 `false` | 時間脈絡規範：不知道就標未知 |
| `recorded_at` | `task_events.ts` | 系統當下就記下了 |
| `ingested_at`（只有 C） | 回填當天（DB 預設 `clock_timestamp()`） | 事後回填一眼可見 |
| `source_ref`（只有 C） | `task_events:<id>` | 可回查原列 |

注意：`ts` 是 `clock_timestamp()`，在交易內 INSERT 時取，比 commit 早幾毫秒；排序以 id 為主、ts 為輔（現有資料兩者同序）。

### 2.4 選 C 時的資料定義

| | 原樣 1:1（`taskev-v1`，C 採用） | 狀態投影（`taskstate-v1`，不採用） |
|---|---|---|
| key | `任務編號#事件id`（`T-0006#4`） | 任務編號（`T-0006`） |
| 事實種類 | 每筆都是 `assert`；沒有 revise／move／retract；supersedes 一律 NULL | created→`assert`、transition→`revise`；其他 46 筆不入帳 |
| body | `{task_id, event_id, kind, from_state, to_state, detail}` | `{state, from, event_id}` |
| 試跑筆數 | 232 | 186 |
| 需要改 facts 的 CHECK 嗎 | 否（kind、`valid_known = (valid_from IS NOT NULL)` 都符合） | 否 |

投影不入帳：試跑已核對「只用 `taskev-v1` 的事實推導出的投影」與「直接從 task_events 推導的投影」雜湊相同（`a_from_b_equal: true`），投影規則留在程式裡，日後改規則不必另開 source。

原樣 1:1 仍有會被寫死的定義，入帳即凍結、事後改不了：key 格式（`T-0006#4`）、body 欄位名、時間取法與 D-3 的 `valid_known` 規則、D-2 的 detail 取捨。

### 2.5 選 C 時的增量同步

- 高水位：source 內最大的 `event_id`；只取 `id > 高水位` 的事件。
- 前綴核對（沿用 `sync_facts`）：既有每一筆都要和 task_events 現況逐欄相同才追加，不同就停下、什麼都不寫。
- **恢復代價**：task_events 只要有一列被改或刪過一次，`taskev-v1` 的前綴核對就永遠不會再過，該 source **永久停住**；唯一出路是開 `taskev-v2` 從頭全量重寫（232＋之後所有事件），v1 標作廢。這是 C 必須建在 B 之上的原因。
- 晚到的事件：BIGSERIAL 在 INSERT 時取號、commit 才可見，理論上小 id 可能比大 id 晚出現。只收 `ts < now() - 5 分鐘` 的事件；發現 `id < 高水位` 卻不在帳內，視同分歧停下。目前 tick 有 advisory lock，實務上不會發生，但要有測試。
- 鎖：沿用 `pg_advisory_xact_lock(schema＋source)`。
- source 命名保留（現有程式缺口）：`legion facts --sync --source <名稱>` 目前接受任何合法名稱並寫入 **inbox** 事實；有人先打了 `--source taskev-v1`，那個名稱會被永久佔走。實作 C 前先加：inbox 事實只能寫 `inbox` 或 `inbox-*`；`taskev-*` 保留。

### 2.6 選 C 時寫進正式帳前的防呆

1. **機密掃描／遮罩，命中就停**：每筆 detail 掃機密字樣（token、password、secret、api key、bearer、`sk-…`、`ghp_…`、`KEY=value` 形式）；命中就整批不寫，列出事件 id，交給人處理（在 task_events 那份清掉或遮罩後再跑；有 B 時需依 2.2 的程序暫停 trigger）。每日增量也一樣，不能只在第一次回填掃。Windows 路徑（現有 5 筆）依 D-2 決定原樣或遮罩使用者目錄。
2. **dry-run**（預設）：筆數、各種類筆數、canonical JSON（時間一律轉 UTC、鍵排序）的 sha256、前後各 5 筆示例、投影 vs `tasks.state`／`tasks.step` 核對；同一份輸入重跑雜湊必須相同。
3. **兩段式確認**：正式寫入要帶 `--confirm <dry-run 雜湊前 12 碼>`；寫入前重算，不符就拒絕。
4. **先寫暫存**：同版程式先寫臨時容器一次，讀回雜湊相同、UPDATE 被 trigger 擋下，才寫正式。
5. **寫入後**：讀回整份重算雜湊、筆數，寫進 `02_data/verify_YYYYMMDD.md`。
6. 單一交易：全部寫入或全部不寫。

### 2.7 選 C 時，定義錯了怎麼辦（D-4）

facts 不能 UPDATE／DELETE，只能另開 source（`taskev-v2`）重新推導，舊的原樣保留可對照；並標註作廢：

- **A：新增只追加的 `fact_sources` 表**：欄位 `source, event('define'|'retire'), definition(JSONB：程式版本 commit、規則摘要), reason, superseded_by, at`；trigger 擋 UPDATE／DELETE／TRUNCATE。某個 source 目前的狀態＝它**最新一筆**紀錄：最新是 `retire` 就是作廢，之後再追加一筆 `define` 可重新啟用。晨報、時光回放只讀目前有效的 source。
- **B：作廢清單寫成程式常數**（例如 `facts.RETIRED_SOURCES = {"taskev-v1": "原因…（YYYY-MM-DD）"}`）：git 版控、可追溯、不改 schema；讀取端直接用這個常數略過。缺點是 DB 本身不知道哪份作廢，直接查表的人看不到。
- 不用 `DROP SCHEMA`（唯一能真正刪掉的方法，等於整套重建，不列入選項）。

### 2.8 detail 文字的去留（D-2，只在選 C 時需要）

detail 有規格審查意見、標題、vault 路徑等自由文字（示例第 4 筆）。風險如實說：

- **入帳會增加風險**：task_events 的列可以刪掉以清除外洩的機密，facts 的不行；而且每日增量會讓**未來**才寫進 detail 的文字也自動永久入帳。現況 232 筆掃不到機密字樣，但不能保證以後也沒有，所以 2.6 的掃描是必要條件，不是選配。
- 選項：
  - A：原樣入帳（掃描命中就停）：最完整，副本可完整核對 task_events。
  - B：只存 `detail_sha256`：能證明 detail 有沒有被改，文字本身仍只在 task_events（有 B trigger 時也不會被改）；外洩時可清。
  - C：只存非文字欄位（kind、狀態、數字欄）：最少，但不再是「原樣」，又要定義取捨。
- 建議 B（雜湊）：在可清除與可核對之間取平衡。
- 各選項的共同代價：C 入帳後才發現漏掃的機密，去 task_events 清掉它，會讓 `taskev-v1` 的前綴核對永久不過（2.5 的恢復代價）——選 A 時 facts 仍留原文，選 B 時雜湊對不上。要避免就得在實作時設計「遮罩標記」（例如核對時容忍 detail 被換成固定的遮罩物件、並另記一筆遮罩事實），這會增加定義，需一起決定。
- 選 B 或 C 時 body 不再含完整 detail，2.4 節的 body 定義與 4.2 節的試跑雜湊都會改變（筆數不變）。

### 2.9 影響

| 對象 | B（trigger） | C（另加回填） |
|---|---|---|
| schema | task_events 加 function＋2 個 trigger | 同左；D-4 A 時加 `fact_sources` |
| 既有測試 | 程式沒有改刪 task_events，預期不受影響（全套未跑，**未驗證**）；測試用 `DROP SCHEMA` 清理不受 trigger 影響 | `tests/test_facts.py` 既有 28 項不受影響（source `inbox` 不變） |
| 新測試 | UPDATE／DELETE／TRUNCATE 被擋；transition 仍正常 | 原樣搬運雜湊穩定、投影＝`tasks.state`、增量只追加、task_events 被改時停下、晚到 id、保留名稱、`--confirm` 不符拒絕、機密命中停下 |
| 晨報 | 無 | 多一行「任務事件帳 +N」；失敗照 `facts_error` 隔離 |
| 時光回放 | 無 | 第一步不動；日後可加任務軌道（vault.json 已約 39 萬字，大小增加未量測） |

---

## 3. 延伸二：決策「當時預期」

### 3.1 目的

決策回顧時把「當時預期會怎樣」和「後來實際怎樣」並排，避免後見之明改寫當初的判斷。事實帳能**自動證明**預期是不是在結果之前寫下（3.5 節定義）。

### 3.2 現況資料（只讀 git）

- 「已決定」表 20 個決策（D2～D21；D1 仍在「待掌舵」）。
- 其中 **12 個**在進「已決定」之前，曾在「待掌舵」表的「建議」欄留下文字，且記下時間不晚於「結果首次出現」（例：D11 建議 2026-11-14 16:44 記下、16:56 結果首次出現）。這是 git 裡**當時可知**的內容。
- **8 個**（D13、D15～D21）直接寫進「已決定」，沒有當時的建議欄可取。
- 注意：「建議」是 Claude 當時的建議，不等於 David 的預期；補記時要寫明來源，不能冒充。

### 3.3 放在哪裡（D-6）

| | A：新節「決策預期對照」（推薦） | B：「已決定」表加欄 | C：不改 inbox，從 facts 取「建議」 |
|---|---|---|---|
| 形式 | 新表 `\| # \| 決策 \| 當時預期 \| 記下日期 \|`，key `E-D21` | `\| # \| 決定 \| 當時預期 \| 執行結果 \| 證據 \|` | 報告用 asof 取該 D 最後一次的「建議」欄 |
| 試跑（在記憶體加一版） | 新增 21 筆：section 1＋assert 20，換表 0 | 新增 21 筆：section 1＋revise 20，**20 筆全標換表** | 0 筆 |
| 動到既有列嗎 | 不動，純追加 | 每列多一格，時光回放顯示 20 列「換表」 | 不動 |
| 未來新決策 | 決定時同一個 commit 在新節加一列 | 決定時同一個 commit 填預期 | 無法記 David 自己的預期 |
| 符合「只追加」 | 是 | 勉強（加格不改原句，但每列都產生 revise） | 是 |

兩個試跑解析都 0 失敗；key `E-Dn` 不以 § 開頭、不重複，符合 `_row_key` 規則。

### 3.4 舊決策要不要補（D-5）

依時間脈絡規範分「當時可知」與「後來才知道」：

- 有當時建議的 12 個：填「事後補記（2026-12-12）：取自 `<commit 前 7 碼>` 當時『建議』欄：…」。內容是當時可知、寫入是事後，兩者都標出來。
- 其餘 8 個：填「（當時未記）」，**不**事後回想補寫。
- 帳本身會證明這些都是事後：它們的 `recorded_at` 都晚於結果。

### 3.5 時間與「預期早於結果」的定義

- `recorded_at`＝寫進 inbox 的 commit 時間（沿用現有推導，不改程式）。
- `valid_from` 一律未知（預期是決定當下的想法，git 只知道何時寫下）。
- **結果首次出現**：該 D 列第一次位在含「執行結果」欄的表、**且該欄非空白**的那筆事實的 `recorded_at`（試跑腳本 `expectation_analysis` 依此實作）。
- 新的報告欄位（建議加在 `legion facts` 報告）：`expectation_before_outcome`＝預期那列（`E-Dn`）的 assert `recorded_at` ≤ 結果首次出現的筆數；事後補記的自然歸到「事後」。

### 3.6 影響

| 對象 | D-6 A 的影響 |
|---|---|
| facts 程式／schema | 無（純新增一節，現有推導就能處理） |
| `test_real_inbox_history_roundtrips` | 仍應通過（每個新 commit 都逐版還原） |
| 晨報 | 改 inbox 的那天會追加約 21 筆（這是 inbox 帳的正常追加，非新帳） |
| 時光回放 | 多一張表，不需改頁面 |
| `/next` | 新表沒有「狀態」欄，`/next` 應略過（實作時要實測，**未驗證**） |
| inbox 規則 | 「規則」段加一句：決定時在「決策預期對照」同一個 commit 記下預期 |

---

## 4. 試跑結果（臨時容器）

### 4.1 資源與隔離

| 輪次 | 時間 | 資源（重工作前） | heavy.lock |
|---|---|---|---|
| 第 1 版 | 16:55 | GPU 4826／8188 MiB、0%；RAM 可用 7.7／32.5 GB；CPU 5%；C 128.5 GB、D 6714.7 GB | 16:55:27 取、16:56:03 釋放 |
| 第 2 版（審查修正後重跑） | 17:06 | GPU 5711／8188 MiB、0%；RAM 可用 10.6／32.5 GB；CPU 13%；C 128.5 GB、D 6714.7 GB | 17:06:06 取、17:13 釋放 |

- 臨時容器：`postgres:16.6`、`legion-design-tmp`、`127.0.0.1:55499`、`--memory 512m`、`--rm`；`Store.init_schema` 建同版 schema，再從正式庫 `pg_dump --data-only -t legion.tasks -t legion.task_events` 灌入（19／232 筆）。每輪用完 `docker stop` 刪除，匿名 volume 一併 destroy。
- 目標防護：腳本用 `conninfo_to_dict` 解析 host／port（未寫依 PGHOST／PGPORT，再無則 5432），只允許本機迴路位址＋55499；拒絕 service、多主機、hostaddr 非本機、host／port 寫成空值；連上後 `facts` 必須 0 筆才寫。離線測試 18 項通過（含 `...:55432` 無 dbname、`?port=55432`、`postgresql:///legion?host=..&port=55432`、`055432`、PGPORT 等繞過寫法）。實測：對 55432 執行 → exit 2 拒絕；對已寫過的臨時庫再跑 → 「facts 不是空的（418）」exit 2 拒絕。
- 正式 legion-db 兩輪後複查：facts 仍只有 `inbox` 169 筆、task_events 232 筆。
- 觀察（非本工作造成）：16:54:30 legion-db 的 stop／start 是主控 session 的 spec #1 冷啟動重測（見 `02_data/verify_20261212.md`「追加：#1 DB 冷啟動重測」）；本工作沒有對 legion-db 下 stop／restart，`pg_dump` 在它恢復後才執行。

### 4.2 數字（第 2 版重跑）

名詞對照：試跑 JSON 與 verify 裡的 `plan_a`／「方案 A」＝本稿的**狀態投影**，`plan_b`／「方案 B」＝**原樣 1:1**（`taskev-v1`），和第 5 節 D-1 的 A／B／C 無關。第 1 版數據（雜湊 e6fc0b50…、4f5208e5…，時間未轉 UTC）只留在 commit 216708c 的同名 JSON。

| 項目 | 結果 |
|---|---|
| 原樣 1:1（`taskev-v1`） | 232 筆（assert 232）；sha256 `bcb323dba6c0…`（時間轉 UTC 後計算），重跑相同 |
| 狀態投影 | 186 筆（assert 19、revise 167），略過 46 筆；sha256 `1841ac65e677…`，重跑相同 |
| 投影核對 | 最後狀態＝`tasks.state` 19/19；revise 數＝`tasks.step` 19/19；**從原樣帳推導的投影＝直接推導的投影（雜湊相同）** |
| 寫進臨時 DB | 186＋232 筆全部被 CHECK 接受；讀回筆數與雜湊相同；UPDATE 被 trigger 擋下 |
| detail 掃描 | 機密字樣 0 筆；Windows 路徑 5 筆；31,918 bytes |
| 人類來源事件 | 12 筆；`by`：claude（David 授權…）2、David 系列 7、User 2、無 1 |
| 預期欄模擬 | 新節 / 加欄各 +21 筆；加欄換表 +20、新節 0；解析失敗 0；有當時建議 12、無 8 |

說明：試跑時原樣帳的 `valid_known` 一律 `true`、body 含完整 detail；若 D-3 選 A（10 筆改為 `false`、`valid_from` 為 NULL）或 D-2 選 B／C（body 不含完整 detail），筆數不變、雜湊會不同。

### 4.3 原樣帳示例 5 筆（detail 超過 80 字截斷）

| seq | key | kind | body 摘要 | recorded_at＝valid_from（UTC） | source_ref |
|---|---|---|---|---|---|
| 0 | T-0006#1 | assert | created → INBOX，detail `{"title": "實戰 A：PipeAI_wmt 架構與測試缺口健檢"}` | 2026-11-11 12:28:38.030528 | task_events:1 |
| 1 | T-0006#2 | assert | transition INBOX → PLAN，detail `{}` | 2026-11-11 12:28:38.052540 | task_events:2 |
| 2 | T-0006#3 | assert | transition PLAN → SPEC_REVIEW，detail `{"risk": "high"}` | 2026-11-11 12:29:18.438261 | task_events:3 |
| 3 | T-0006#4 | assert | transition SPEC_REVIEW → PLAN，detail `{"findings": ["矛盾：目標寫「報告以文字產出（不寫檔）」，但驗收指令…（截斷）` | 2026-11-11 12:29:33.744810 | task_events:4 |
| 4 | T-0006#5 | assert | transition PLAN → SPEC_REVIEW，detail `{"risk": "high"}` | 2026-11-11 12:30:09.820030 | task_events:5 |

投影的 5 筆示例（同 5 個事件，key `T-0006`，assert→revise×4，supersedes 0→1→2→3）見 JSON `plan_a.samples`。

### 4.4 未驗證

- task_events 加 trigger 後全套測試（444 項）是否全過。
- `/next` 遇到沒有「狀態」欄的新節會不會略過。
- 原樣帳的 detail 帶進時光回放後 vault.json 增加多少。
- 增量同步、晚到 id、`--confirm`、保留名稱、機密掃描：只是設計，尚未實作。

---

## 5. 需要 David 決定的點

D-1 只決定 task_events；預期欄只看 D-5、D-6。D-2～D-4 只在 D-1 選 C 時需要回答。

| 代號 | 問題 | A | B | C |
|---|---|---|---|---|
| D-1 | task_events 怎麼處理 | 不做 | **task_events 加只追加 trigger（推薦）**：可撤回、無不可逆資料、達成不能改刪；回填可日後再做（trigger 未被暫停或拔除時內容相同；期間沒有副本可偵測竄改） | B＋原樣回填進 facts（`taskev-v1`）：多副本核對與同一條時間軸，代價是不可逆入帳 |
| D-2 | （D-1 選 C 時）detail 文字 | 原樣入帳（掃描命中就停） | **只存 sha256（推薦）**：可核對、外洩時文字仍可清 | 只存非文字欄位 |
| D-3 | （D-1 選 C 時）人類來源事件的成立時間 | **David／User／無 by 的 10 筆標未知，claude 依授權的 2 筆用 ts（推薦）** | 12 筆都用 ts | — |
| D-4 | （D-1 選 C 時）定義錯時的作廢標註 | **只追加 `fact_sources` 表（推薦）**：DB 本身看得到狀態，可重新啟用 | 作廢清單寫成程式常數（git 版控） | — |
| D-5 | 舊決策的「當時預期」 | **12 筆取當時建議欄、標事後補記；8 筆標當時未記（推薦）**：只用當時可知的內容 | 20 筆全標當時未記 | 不列舊決策，只從下一個決策開始 |
| D-6 | 「當時預期」放哪 | **inbox 新節「決策預期對照」（推薦）**：純追加、0 列換表 | 「已決定」表加欄（20 列換表） | 不改 inbox，只從事實帳取建議欄 |

回覆範例（全照推薦）：`D-1 B、D-5 A、D-6 A`；若 D-1 選 C，再加 `D-2 B、D-3 A、D-4 A`。決定後再寫 spec 與實作；任何寫入正式帳的步驟都會先貼 dry-run 雜湊等確認。

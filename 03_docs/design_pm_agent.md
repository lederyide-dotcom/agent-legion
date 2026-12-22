# 設計稿：產品開發經理 agent（跨專案進度管控）

版本：v0.1（草稿）｜日期：2026-12-13｜作者：DavidY-tw（AI 草擬）｜分支：`claude/pm-agent-design-f23b5b`
對應 spec：`03_docs/spec_pm_agent.md`（第一階段）
狀態：設計稿，未實作。本稿不改任何程式、排程、容器與 DB。

---

## 0. 一段話摘要

把 2026-12-12～13 主控 session「總指揮＋子代理」的做法正式化成一個**產品開發經理（PM）agent**：它不寫程式，只做「定下一步 → 拆解 → 派工 → 驗收 → 記錄 → 報告與請示」。
**推薦方案：判斷放在技能（PM 技能＋Claude Code 主 session），邊界與帳放在 Legion 程式（新增唯讀為主的 `legion pm` 子命令與只追加的 `pm_events` 表）**，不改 Legion 既有狀態機。這沿用 Legion 本身的設計原則「判斷交給 LLM，邊界交給程式」（`03_docs/spec.md`「已知背景」）。
第一階段只做「看得清、記得住、算得出」：跨專案快照、優先排序、資源鎖、只追加帳本、五項指標、晨報接上、PM 技能草稿；**不自動派工、不新增排程**。

---

## 1. 定位

### 1.1 做什麼、不做什麼

| PM 做 | PM 不做（交給誰） |
|---|---|
| 讀狀態、選下一步、拆成可驗收的小任務 | 寫程式、改設定（開發子代理） |
| 寫派工說明、決定模型與執行環境 | 寫測試、跑大量測試（開發子代理；驗證腳本） |
| 核對：**主要結果自己重跑**，不採信自述 | 審查 diff（獨立審查子代理，新 context） |
| 記錄到只追加帳本、產生輪次報告 | 研究與查文件（研究子代理） |
| 彙整需要 David 決定的事，一次問、附推薦 | 代替 David 做屬於「必須問」的決定 |
| 排程重工作、取放資源鎖 | 動其他專案的容器、行程、分支 |

### 1.2 和既有東西的關係

| 既有 | 層級 | 和 PM 的關係 |
|---|---|---|
| `dev-orchestrator-tw` 技能 | **單一專案內**的派工細則（路線、模型、隔離環境、派工單、Docker／WSL 規則） | PM 在**專案之上**決定「這輪做哪個專案的哪件事」，選定後照 dev-orchestrator-tw 的派工單與安全規則派出。PM 技能只引用它，不複製它的內容（它正由主控 session 更新中，本稿只讀）。 |
| `autonomous-dev-loop`、`/next` | 子代理在 repo 內的執行方式 | 派工說明要求子代理依它們執行 |
| Legion runner（`legion tick／run`） | 單一任務的閉環狀態機（INBOX→…→DONE） | 第三階段起，PM 可把「適合 Legion 跑」的任務用 `legion idea` 投遞；PM 本身**不是** Legion 狀態機裡的角色 |
| `portfolio.md` | 跨專案總表（主控 session 建立中） | PM 的**唯一跨專案任務清單**；PM 只讀，不改（見 2.2） |

---

## 2. 狀態來源

### 2.1 清單

| 來源 | 路徑 | PM 讀什麼 | PM 可寫？ |
|---|---|---|---|
| 專案總表 | `D:\202611_agent-legion\03_docs\portfolio.md` | 專案清單、每專案 repo 路徑、目前目標、待辦、期限、等誰、預估投入與效益 | **否**（第一階段由主控 session 維護；見 7.4） |
| 各專案 spec | `<repo>\03_docs\spec.md` | 驗收標準勾選狀態、「必須停下來問」清單 | 否 |
| 各專案收件匣 | `<repo>\03_docs\inbox.md`（Legion 有；其他專案目前沒有） | ⏳／⛔ 列、D 決策 | 否 |
| 各專案進度 | `<repo>\03_docs\progress.md` | 「卡在 David」段、最後更新日期 | 否 |
| 各專案驗收紀錄 | `<repo>\02_data\verify_*.md` | 最新一份的日期（新鮮度） | 否 |
| git 狀態 | 各 repo | 目前分支、HEAD、是否有未提交變更、領先 main 幾個 commit | 否（只用 `git --no-optional-locks`，避免連 `git status` 都去改 `.git/index`） |
| Legion 事實帳 | `src/legion/facts.py`、DB `facts` 表 | inbox 歷次版本（D 決策何時提出、何時有結果 → 等人時間） | 否 |
| Legion 任務 | DB `tasks`、`task_events`、`agent_runs`、`02_data/cost_ledger.csv` | WAIT_HUMAN、HALT、花費 | 否 |
| **PM 帳本** | DB `pm_events`（新表，只追加） | PM 自己的派工、核對、請示、心跳 | **是**（唯一寫入處） |
| **PM 輪次報告** | `vault/AI/reports/pm-<YYYY-MM-DD>-<HHMMSS>-<round_id>.md` | — | **是**（放這裡是為了讓既有每小時文件庫發布直接帶上手機，見第 9 節） |

### 2.2 為什麼以 portfolio.md 為唯一跨專案清單，各專案檔案只當「新鮮度訊號」

三個專案的文件格式不一致：Legion 有 `inbox.md` 表格；Open WebUI 檢查台只有 `progress.md` 的條列段落；空品網頁沒有 `03_docs/`。若 PM 去解析每個專案各自的格式，等於替每個專案寫一個猜測式解析器，格式一改就默默讀錯。
做法：**任務與「等誰」只從 portfolio.md 讀**；各專案自己的檔案只取「可機械判定」的訊號（檔案最後 commit 時間、最新 verify 日期、spec 未勾驗收數、git 狀態）。portfolio.md 格式不符合約定時**報錯停下**（exit code 2），不猜。

### 2.3 portfolio.md 最小欄位約定（給主控 session 參考，本 session 不改該檔）

`legion pm snapshot` 需要每個專案至少能讀到下列資訊；欄位名稱以主控 session 實際產出的為準，第一階段實作時先讀該檔再寫解析器，對不上就在 `02_data/pm/portfolio_contract_gap.md` 列差異、把缺的欄位當「未知」處理並在快照標 `missing`，不自行補值。

| 需要的資訊 | 用途 | 缺了怎麼辦 |
|---|---|---|
| 專案代號、repo 絕對路徑 | 讀狀態、防寫錯 repo | **報錯**（沒有就無法運作） |
| 是否公開（例如空品網頁 main＝公開網站） | 對外發布判定 | 視為「公開」（保守） |
| 待辦項目：編號、內容、狀態 | 排序 | 該專案只出新鮮度、不出待辦 |
| 期限（日期或空） | 優先規則第 1 層 | 視為無期限 |
| 等誰（David／AI／外部／空） | 優先規則第 2 層、請示彙整 | 視為 AI 可做 |
| 預估投入（S／M／L）、效益（H／M／L） | 優先規則第 3 層 | 視為 M／M |
| 不可碰的分支或資料夾（例如 `claude/optimize-2027`） | 派工「不可動」清單 | 視為無；但 PM 永遠不碰非自己開的分支 |
| 待辦最後更新日期 | 排序的「停滯天數」 | 改用該專案 repo 最後一次 commit 的時間（較粗，快照標 `stale_source=repo`） |

「領先 main 數」以 repo 的預設分支為準：有 `main` 用 `main`，否則用 `master`（例如 target-repo-b），兩者都沒有就記 `null`。

---

## 3. 每輪流程

```
 ┌─ 0 開輪：寫心跳 round_start；檢查上一輪是否中斷、距上次成功輪多久
 │
 ├─ 1 讀狀態：legion pm snapshot（portfolio＋各 repo 新鮮度＋git＋Legion DB）
 │            ＋ legion pm guard --record（記下每個 repo 的 HEAD 與 porcelain 雜湊）
 │
 ├─ 2 選下一步：legion pm rank（程式排序）→ PM 依判斷微調並寫理由
 │      規則：①有期限（近者先）→ ②被擋住待人處理（先彙整請示）→ ③投入少效益大
 │      同層再比：停滯天數長者先 → 編號小者先
 │
 ├─ 3 拆解：單一派工預估 >60 分鐘或驗收不能自動化 → 先拆（沿用 dev-orchestrator-tw）
 │
 ├─ 4 資源：legion pm resources（GPU／RAM／CPU／磁碟）＋ legion pm lock status
 │      重工作要先 legion pm lock acquire；拿不到就改派不需鎖的工作
 │
 ├─ 5 派工：依 3.2 範本；事件 dispatch 入帳
 │
 ├─ 6 核對：子代理回報的「主要結果」PM 自己重跑（3.3）→ 事件 verify（含 claim／rerun）
 │
 ├─ 7 審查：另開新 context 的審查子代理看 spec＋起點 commit＋diff＋證據 → 事件 review
 │      必修 >0 → 回到 5（同一項最多 2 輪，之後升級 Opus 重切或列為請示）
 │
 ├─ 8 收尾：legion pm guard --check（其他 repo 有沒有被動到）；釋放鎖
 │
 └─ 9 報告：legion pm report 產生輪次報告（vault/AI/reports/pm-*.md）＋ 請示彙整（一次、附推薦）；寫心跳 round_end
```

### 3.1 一輪的上限

- 會寫檔的子代理同時最多 3 個（沿用 dev-orchestrator-tw）；一輪合計最多 6 個子代理。
- 一輪最長 90 分鐘；超過就收尾報告，未完成的寫成交接。
- 重工作（GPU、Docker 建置、全套 pytest、PDF 產製等）**全機同時只有一個**，不分專案。

### 3.2 派工說明範本（PM 層，包在 dev-orchestrator-tw 派工單外面）

```
任務：<專案代號>/<項目編號> <一句話>（回覆用繁體中文；這個編號就是帳本的 item_id）
輪次：<round_id>
repo（絕對路徑）：<D:\...>；分支／worktree：<名稱>
第一步必做：執行 `git -C <repo 絕對路徑> rev-parse --show-toplevel` 與 `git -C <repo> branch --show-current`，
  兩者和上面不符就停下回報，不要開始改檔。
其餘照 dev-orchestrator-tw「派工單」格式：只能改／不可動／驗收／完成後／卡關。
路徑規則：寫檔用 Write／Edit；PowerShell 的 [IO.File] 一律絕對路徑（相對路徑會解析到程序工作目錄，不是 Set-Location 的位置）。
重工作：先設環境變數 `LEGION_HEAVY_LOCK=<PM 提供的鎖檔絕對路徑>`，再 `legion pm resources`、`legion pm lock acquire --owner <你的代號> --task <項目編號> --round <round_id>`；結束立刻 `legion pm lock release --owner <你的代號> --round <round_id>`。
回報格式（PM 會照著重跑，寫不出來就算未完成）：
  claims:
    - cmd: <PM 可直接重跑的指令，絕對路徑>
      expect: <關鍵輸出，例如 "57 passed" 或 exit 0>
      evidence: <02_data/... 路徑>
  changed_files: [...]
  commits: [...]
  open_questions: [...]   # 只列屬於「必須停下來問」的
```

### 3.3 核對規則（不採信自述）

| 子代理回報的東西 | PM 怎麼核對 |
|---|---|
| 測試通過 | 自己在同一 commit 重跑該測試指令（重工作要取鎖）；比對通過數 |
| 數字指標（分數、耗時） | 重跑一次或至少重算 CSV；差異超過回報值 5% 記為推翻 |
| 「已 commit」 | `git -C <repo> log --oneline <起點>..HEAD`、`git show --stat` |
| 「沒動到其他地方」 | `legion pm guard --check`：所有 portfolio repo 的 HEAD 與 porcelain 雜湊和開輪時相同（預期會變的那個 repo 例外，且只能在派工的分支上變） |
| 產生了檔案 | 檔案存在、非空、雜湊寫入 verify |

每筆 `verify` 事件都記 `claimed_pass`（子代理是否宣稱通過）、`result`（PM 重跑結果 pass／fail）與 `overturned`（宣稱通過但重跑不符）。重跑結果和 claim 不符 → `overturned=true`，該項退回，不得在報告中寫成完成。全套測試太重時，至少重跑「這次改動對應的測試＋一個冒煙測試」，並在報告標明未跑全套。

---

## 4. 權限邊界

**直接沿用** `C:\Users\User\.claude\CLAUDE.md`「推理與自主程度」一節，PM 不另訂一套：

- 技術選擇（架構、做法、資料結構、測試方式、選項取捨、要不要修審查意見）→ PM 自己採推薦方案直接做，決定與理由寫進輪次報告或 verify，回報時一句帶過。
- **只有下列才問 David**：花錢或新增付費服務；刪除原始資料或未合併的工作；對外發布（push main、更新公開網站、寄出訊息）；需要系統管理員權限或改系統設定；產生或提供密碼與 key；專業領域判斷（工程規範、tag 命名、評測答案對錯）。
- 問的方式：全部彙整成一張清單，每項給 A／B／C 代號與推薦；David 用代號回覆（記憶：用選項窗或代號回覆）。另外 **PM 自訂「一輪最多問一次」**（這是 PM 為了減少打擾加的限制，不是全域規則原文）。
- 等 David 的事不擋其他工作：先做不受影響的部分；報告中列成「你要做的事」。
- 各專案 spec 自己的「必須停下來問我」比全域更嚴時，派到該專案的工作以該專案為準。例：Legion spec 的「任何 worktree 與 `vault/AI/` 以外的寫入要問」約束的是 Legion runner 派出的 agent；PM 在 Legion repo 內開發 `legion pm` 時，照 `spec_pm_agent.md` 自己的「必須停下來問我」（寫 heavy.lock、pytest 暫存目錄已列為例外）。
- 全域六類以外、但已有依據要問的事：安裝技能／MCP／plugin／hook（Legion `spec.md`「必須停下來問我」）、改變對外介面（dev-orchestrator-tw「必須停下來問 David」）、新增或修改排程（2026-12-12 progress「改排程屬對外介面，需 David 決定」的前例）。PM 照這些依據問，不另外擴大。
- 已知的專案層授權（記憶：push 範圍）：空品 repo 的 `claude/*` 分支可自行 push 開 PR；main 是公開網站仍要問。PM 不擴大這些授權，只照用。

---

## 5. 專職角色與模型分工

| 角色 | 模型 | context | 能做 | 不能做 |
|---|---|---|---|---|
| 經理（PM） | Opus | 主 session（握有本輪脈絡） | 讀狀態、排序、拆解、派工、重跑核對、寫帳與報告、請示 | 大段寫程式（超過約 20 行的修改一律派出去） |
| 開發 | Sonnet | 子代理，每項一個 | 在指定 repo／worktree 改程式、寫測試、跑自己的驗收、寫 verify | 改「只能改」以外的檔案；push main |
| 審查 | Opus | **新 context**（`code-reviewer` 子代理），只給 spec、起點 commit、diff、證據 | 判必修／建議 | 改檔（唯讀） |
| 驗證 | Haiku 或純腳本 | 子代理或直接腳本 | 盤點、讀 log、算指標、跑固定驗收指令 | 判斷對錯（只回報輸出） |
| 研究 | Sonnet | 子代理 | 查官方文件、比較方案、寫研究筆記 | 改程式 |

升級規則沿用 dev-orchestrator-tw：Haiku 結果不完整 → Sonnet；Sonnet 同一項失敗 2 次 → Opus 先重切任務再派。極難問題才用 Fable，且要 David 明說（可能耗額外額度）。

---

## 6. 資源排程

### 6.1 主機與既有分工

- GPU：RTX 4060 8GB；同時只跑一個重 GPU 服務。RAM 32GB。
- 磁碟：C 系統用（不放大檔）、D 機械碟放專案、F 是 SSD（SD 模型與 ComfyUI；`F:\SD\models` 唯讀）、E 小碟（記憶：磁碟分工）。
- 已知在跑的別人的東西：Ollama（Windows 原生 11434）、open-webui 等容器、Legion 的 `legion-db`、每小時手機同步排程、每天晨報排程。PM 不停、不重啟、不重建它們。

### 6.2 共用鎖 `heavy.lock`

- 路徑：`C:\Users\User\AppData\Local\Temp\claude\s\618788463740\scratchpad\heavy.lock`（目前各專案代理共用的位置）。（2026-12-22 後續：已搬到 `D:\_agent_shared\locks\heavy.lock`，並設為使用者環境變數 `LEGION_HEAVY_LOCK`；見第 12 節第 1 點、portfolio L5）
- 目前用法（12/12 起）：重工作前建檔、跑完刪檔；內容格式沒有統一。
- PM 的工具 `legion pm lock`（路徑一律由環境變數 `LEGION_HEAVY_LOCK` 提供，程式內**不寫預設值**、未設定就報錯：repo 有公開規劃，本機暫存路徑不進版控；PM 技能在自己呼叫時設定這個變數，並在派工說明裡把路徑交給子代理）：
  - 取鎖用「不存在才建立」的原子操作（`O_CREAT|O_EXCL`），內容寫 JSON：`owner`、`project`、`task`、`pid`、`acquired_at`、`ttl_min`（預設 90）。
  - 讀到**非 JSON 內容**（別的代理手寫的）也視為「有人持鎖」，用檔案修改時間算年齡。
  - 超過 TTL 的鎖**不自動搶**；要加 `--steal-stale` 才會搶，並寫事件 `lock_steal`（含原持有者內容）。取鎖、放鎖也都入帳（`lock_acquire`／`lock_release`）。
  - 測試一律把 `LEGION_HEAVY_LOCK` 指到暫存路徑，不碰真實鎖檔。
- 風險：這個路徑在某個 session 的 scratchpad 底下，重開機或清理可能被清掉（清掉＝鎖被意外釋放）。是否搬到持久位置是**跨代理的約定**，由主控 session 統一決定（見 12「給主控 session 的備註」）；PM 只照目前約定用。

### 6.3 開工前資源檢查（`legion pm resources`）

| 項目 | 指令來源 | 不開重工作的門檻（第一階段預設，可調） |
|---|---|---|
| GPU 記憶體 | `nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits` | GPU 工作：可用 < 3 GB 或使用率 > 50% |
| RAM | `psutil.virtual_memory()`（psutil 目前不在 `pyproject.toml`／`requirements.lock`，第一階段要鎖版本補進兩檔；屬安全安裝政策「自動」級） | 可用 < 4 GB（12/12 實測可用約 7.7／32.5 GB，門檻不能設太高） |
| CPU | 取樣 1 秒 | > 80% |
| 磁碟 | 各槽剩餘 | C < 20 GB 時不在 C 寫任何大檔；目標槽 < 預估用量 ×2 |

結果寫入事件 `resources`，輪次報告附一行（與 12/12 verify 的寫法一致）。

---

## 7. 事前驗屍（假設半年後失敗了，最可能的原因）

| # | 失敗情境 | 實例／依據 | 對策 | 第一階段落實到哪 |
|---|---|---|---|---|
| 1 | **信任子代理自述**：報告寫通過、其實沒過或跑錯 commit | 12/12 主控重跑才發現多處差異；Legion VERIFY 本來就「不採信自述」 | 回報必須是可重跑的 `claims`；PM 重跑主要結果；推翻率當指標公開 | `verify` 事件含 claim 與 rerun；指標「推翻比例」 |
| 2 | **搶資源**：兩個代理同時跑全套 pytest／GPU，互相拖垮或 OOM | 12/12 Legion 全套 pytest（約 16:19 開跑）跑到 16:25 時 Open WebUI 代理取得 heavy.lock，重疊約 5 分鐘 | 共用 heavy.lock、原子取鎖、資源門檻；拿不到鎖改派輕工作 | `legion pm lock`、`legion pm resources` |
| 3 | **寫錯 repo**：相對路徑解析到程序工作目錄 | PowerShell `[IO.File]` 用的是 .NET 目前目錄，不跟 `Set-Location`；Legion 事故 4 回灌繼承了錯的 repo | 派工說明第一步驗 toplevel；路徑一律絕對；開輪記錄所有 repo 的 HEAD／porcelain，收尾比對 | `legion pm guard --record／--check` |
| 4 | **決策堆積**：請示越積越多，David 一次看不完，專案全部停在等人 | Open WebUI 檢查台「卡在 David」4 項並存；Legion D1 自 11/14「之後再說」 | 一輪最多一次請示、每項附推薦與「擋住什麼」；未回覆 >3 天的請示排到晨報第一行；等人項 >5 時不再開會產生新請示的工作，改做不受影響的部分 | 指標「等人平均時間」＋快照的 `asks_open`；晨報顯示 |
| 5 | **額度用完、排程沉默停擺** | 2026-12-07～08 帳號每週額度用完，晨報缺兩份、整段無通知，12/08 23:00 後才自動恢復 | 每輪寫心跳；**PM 排程啟用後**（設了 `LEGION_PM_EXPECTED_INTERVAL_H`），晨報在缺口超過預期間隔時把「PM 已 N 小時沒跑」放第一行；恢復後補一份涵蓋缺口期間的報告；額度外的即時通知要另一個不耗 Claude 額度的機制（P-3，David 決定）。第一階段沒有排程，只計算缺口、不警示，免得手動試跑後每天誤報。前提：推播目前送不出（D8，Remote Control 沒開），David 要看晨報檔或手機文件庫才會看到 | 心跳事件、快照的 `last_round_gap_h`、晨報 `pm` 區塊 |
| 6 | **context 壓縮**：長輪次中途被摘要，PM 忘了派了什麼、核對到哪 | 本專案長 session 多次壓縮；dev-orchestrator-tw「狀態存在檔案，不靠對話記憶」 | 每個動作先入帳再做；輪次報告邊做邊寫；新 context 只要讀 `legion pm snapshot`＋上一份輪次報告＋未關閉的 dispatch 事件就能接手 | `pm_events` 只追加、`legion pm snapshot` 含未關閉派工 |
| 7 | **越權**：PM 把「技術選擇自主」擴大解讀成可以 push、刪分支 | 空品 repo 另有子代理在 `claude/optimize-2027` | 權限邊界只引用全域規則；portfolio 的「不可碰」欄進派工「不可動」；guard 檢查非派工分支是否被動 | 派工範本、guard |
| 8 | **PM 自己變成瓶頸**（每件事都要 Opus 重跑，額度燒在核對） | — | 核對只重跑「主要結果」；機械驗收交給腳本與 Haiku；每個驗收項記花費，超過中位數 3 倍的列入報告 | 指標「每個驗收項花費」 |

---

## 8. 指標

時間一律台北時區（Asia/Taipei），週＝ISO 週（週一 00:00 起）。來源都是 `pm_events`（必要時加 Legion 既有表），由 `legion pm metrics --week <YYYY-Www>` 計算並追加到 `02_data/metrics.csv`（日期、commit、指標、數值、指令，沿用 verification 規則）。每個事件種類的必要欄位與公式的精確寫法以 `spec_pm_agent.md`「事件欄位與指標公式」為準，下表是摘要。

| 指標 | 定義（怎麼算） | 資料來源 |
|---|---|---|
| 每週打擾 David 次數 | 該週有 `ask` 事件的**不同 `round_id` 數**（一輪的請示是一次彙整，算一次）＋ Legion 該週 `task_events.kind='human_touch'` 筆數中**不是**由 PM 請示帶出的（`ask` 的 `legion_task_ids` 列到的任務除外，避免重複算）。另列「請示項數」供參考 | `pm_events.kind='ask'`；`task_events` |
| 一次通過驗收比例 | 分母：該週 `close(outcome=done)` 的 `item_id`（放棄的另計）。分子：其中最早一筆 `verify` 的 `result='pass'`，且最早一筆 `review` 的 `must_fix=0` 的項目。沒有 `review` 的項目算不通過（流程要求一定審查） | `verify`、`review`、`close` |
| 核對後推翻子代理報告比例 | 分母：該週所有 `verify` 事件（每筆都必須帶 `claimed_pass`）中 `claimed_pass=true` 者。分子：其中 `overturned=true` 者 | `pm_events.kind='verify'` |
| 等人平均時間 | 該週**有回覆**的請示：`answer.answered_at − ask.ts`（小時）取平均；`answered_at` 是 David 實際回覆的時間，不是 PM 入帳時間。另列「截至週末仍未回覆數與最久天數」 | `ask`／`answer` 以 `ask_item_id` 配對 |
| 每個驗收項花費 | 項目算在 `close` 那一週；把該 `item_id` 所有 `dispatch`／`verify`／`review` 事件的 `tokens`、`duration_s`、`cost_usd` **加總**（不是首尾牆鐘時間），報中位數與最大值；某欄全缺值的項目不計入該欄（訂閱制子代理沒有美元）；沒有 `close` 的項目不計入，另列「進行中項數」 | `dispatch`／`verify`／`review` |

已知限制（不確定處照實寫）：Claude Code 子代理的用量從 Agent 工具結果取得 token 與耗時，換算美元不可靠，所以「花費」以 token 與耗時為主；這點第一階段實作時要先確認 Agent 工具結果實際有哪些欄位，查不到的欄位記空值、不估算。

---

## 9. 怎麼接上既有機制

| 既有機制 | 接法 | 階段 |
|---|---|---|
| `legion brief` 晨報（排程 legion-daily-brief，每天 08:00） | `build()`（非同步、可查 DB）查好 `pm_events` 後傳入，晨報 JSON 多一個 `pm` 區塊：上次 PM 輪次距今小時數、未回覆請示數與最久天數、heavy.lock 狀態；`render()` 多一節。**`headline()` 只在「設了 `LEGION_PM_EXPECTED_INTERVAL_H` 且缺口超過它」或「有請示超過 3 天未回覆」時才加字**，第一階段沒排程、不設該變數，所以缺口不會讓推播內容改變。排程 prompt 不必改（它只讀 `headline` 等欄位）。注意推播目前送不出（D8） | 一 |
| 手機文件庫（claude.ai artifact，每小時排程發布 vault） | 輪次報告寫在 `vault/AI/reports/pm-*.md`，既有 `vault-json`＋每小時發布就會帶上，不新增發布流程 | 一 |
| 手機互動頁回答（legion-phone-bridge） | PM 的請示改成可在手機用代號回答 | 二 |
| 排程（`C:\Users\User\.claude\scheduled-tasks\`） | 新增 `pm-round`（例如每天 08:30，接在晨報之後）。**新增排程要 David 決定（P-1）** | 二 |
| `dev-orchestrator-tw` 技能 | PM 技能在「派工」一步直接說「照 dev-orchestrator-tw 派工單與隔離環境規則」；不複製內容，避免兩份規則分歧 | 一（技能草稿） |
| Legion 事實帳 | 等人時間的歷史值可由 `facts` 推得（D 列首次出現 → 移到「已決定」）；第一階段先以 `pm_events` 為準，事實帳只做交叉核對 | 二 |
| `legion idea`（Legion 自己跑閉環） | PM 把「Legion 白名單 repo 內、低風險」的任務直接投遞給 Legion，而不是派 Claude Code 子代理 | 三 |

---

## 10. 實作方案比較

| 面向 | 方案 A：純排程＋技能 | 方案 B：Legion 狀態機新增 PM 角色 | 方案 C：獨立服務（Agent SDK 常駐＋Web 介面） | **推薦：A＋（技能判斷＋Legion `pm` 子命令管邊界與帳）** |
|---|---|---|---|---|
| 做法 | PM 技能＋一個排程跑 Claude Code session；狀態全在 md 檔 | 在 `tasks` 狀態機加 PM 角色／狀態，由 runner 以 `claude -p` 呼叫 PM | 另寫常駐程式，用 Agent SDK 呼叫模型，自帶看板 | 技能做判斷；`legion pm` 提供快照、排序、鎖、帳本、指標、guard；不動 Legion 狀態機 |
| 開發量 | 最小（只寫技能） | 大（新狀態、測試、README 覆蓋測試、bench） | 最大 | 中（8 個子命令＋1 張表＋晨報一節＋技能） |
| 規則是否被程式強制 | 否：鎖、只追加、guard 都靠 prompt 自律 | 是 | 是 | 是（關鍵邊界進程式；判斷留給 LLM） |
| 指標可計算 | 難：散在 md，格式會漂 | 可：沿用 `task_events` | 可 | 可：`pm_events` 結構化、只追加 |
| 額度與花費 | 訂閱額度 | `claude -p` 也是訂閱額度，但每次呼叫是新 session，PM 需要的長脈絡要每次重灌，額度耗得多 | Agent SDK 需要 API key（Legion spec 已列為新增付費項目，必須問） | 訂閱額度；`legion pm` 子命令本身不呼叫模型（0 額度） |
| 和 Legion 原則的衝突 | 無 | Legion 狀態機是「單一任務、單一 repo」的閉環；PM 是跨專案、長期、要跟 David 對話的角色，硬塞進去要改狀態清單（Legion spec 列為必須問），而且違反「一張任務一個 worktree」的風險判定前提 | 重造晨報、手機頁、帳本 | 無：沿用「判斷交給 LLM、邊界交給程式」 |
| 無人值守 | 靠排程；額度用完就沉默 | 同左，另外 dev-orchestrator-tw 不建議 Windows 工作排程器無人跑 `claude -p` | 可常駐，但要 API key | 靠排程；沉默由心跳＋晨報偵測（`legion pm` 不耗額度） |
| 主要風險 | 規則漂移、無法驗證 PM 是否守規矩 | 開發大、改核心狀態機可能弄壞已驗收的項目（spec 27 條中 24 條已勾） | 花錢、維運新服務 | 技能與程式兩邊要同步（以 README 覆蓋測試＋技能章節檢查守住） |

**推薦 A＋，理由**：
1. 需要強制的只有少數幾件事（鎖、只追加、別動其他 repo、指標可算），這些用小而可測的程式就夠；「下一步做什麼」本來就是判斷題，放在技能裡最便宜也最好改。
2. 不改 Legion 狀態機，spec 已勾的 24 條（共 27 條）與 468 項測試不受影響。
3. 不需要 API key 或新付費服務。
4. 第一階段做完，方案 A 的「排程化」只是第二階段加一個排程；若日後真的需要方案 C，`pm_events` 與 `legion pm` 可以直接沿用。

---

## 11. 分階段

| 階段 | 範圍 | 觸發方式 | 需要 David |
|---|---|---|---|
| **一（本 spec）** | `legion pm` 八個子命令（log、snapshot、rank、resources、lock、guard、metrics、report）；`pm_events` 只追加表；晨報 `pm` 區塊；PM 技能草稿（放 repo，不安裝）；一次真實唯讀試跑 | 手動：主控 session 或 David 開的 session 依技能草稿跑一輪 | 不需要（全在 Legion repo 與 DB 內，屬技術選擇） |
| 二 | 排程化（每天固定輪次）；請示可在手機回答；心跳缺口的額度外通知；事實帳交叉核對等人時間 | 排程 | P-1、P-3 |
| 三 | 自動派工（含投遞 Legion）、跨專案自動資源排程、依指標調整模型分工 | 排程 | 視當時情況另列 |

---

## 12. 給主控 session 的備註（不屬 David 決定，屬跨代理約定）

1. **heavy.lock 位置**：目前在 `...\scratchpad\heavy.lock`（某 session 的暫存資料夾），重開機或清理會消失＝鎖被意外釋放。建議統一搬到持久位置（例如 `D:\_agent_shared\locks\heavy.lock`），並統一內容為 JSON（owner、project、task、pid、acquired_at、ttl_min）。PM 的實作只從環境變數 `LEGION_HEAVY_LOCK` 讀路徑（程式內無預設），搬家時只改環境變數。（2026-12-22 後續：已完成，見 portfolio L5）
2. **在 worktree 裡試跑的路徑**：Legion 的 vault 與資料夾以程式所在根目錄為準（`config.py`）。在 worktree 實作時，真實試跑要設 `LEGION_PORTFOLIO`、`LEGION_VAULT` 指向主 checkout `D:\202611_agent-legion`，否則讀不到 portfolio、輪次報告也不會被每小時發布帶上手機。
3. **portfolio.md 欄位**：見 2.3；若能在總表加上「期限、等誰、預估投入、效益、不可碰的分支」，PM 排序就不必猜。
4. **dev-orchestrator-tw**：PM 技能會引用它的「派工單」「隔離測試環境」「必須停下來問」三節（以節名引用，不依節號）；若更新時改了節名，請在 progress 留一句。

---

## 13. 需要 David 決定的點

只列屬於權限邊界的事。第一階段不需要任何一項就能開工；這些是第二階段開始前要定的。

**P-1　PM 排程化**（依據：新增排程有「改排程屬對外介面，需 David 決定」的前例，2026-12-12 progress；dev-orchestrator-tw「改變對外介面」要問；另外會增加額度消耗）
- A：每天 1 輪，08:30（接在 08:00 晨報後），一輪上限 6 個子代理、90 分鐘 ← **推薦**（先觀察一週的指標與額度，再決定要不要加）
- B：每天 2 輪（08:30、19:30）
- C：先不排程，維持 David 或主控 session 手動叫它

**P-2　PM 技能上傳成 claude.ai 帳號技能**（依據：Legion `spec.md`「必須停下來問我」：安裝 skill 要問）
- A：第一階段驗收通過後上傳為 `pm-manager-tw` ← **推薦**（之後每個 session 都能叫用，和 frontier-proposal-tw 同方式）
- B：不上傳，只放在 `03_docs/skills/pm-manager-tw/`，需要時讓 session 讀檔
- C：併進 dev-orchestrator-tw，不另立技能

**P-3　額度用完時的「額度外」通知**（依據：全域規則「改系統設定」；選項 A 要新增 Windows 工作排程器項目，選項 C 要 bot token）
- A：Windows 工作排程器每 6 小時跑一個**不呼叫 Claude** 的檢查腳本，PM 或晨報超過 26 小時沒動就跳 Windows 通知（只在本機，回家才看得到）
- B：不加；只在額度恢復後的第一份晨報／輪次報告第一行標出缺口並補報 ← **推薦**（第一階段先這樣，觀察一次實際缺口再說）
- C：接 Telegram（要 bot token＝金鑰，且是對外服務）

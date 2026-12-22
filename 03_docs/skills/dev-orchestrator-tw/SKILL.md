---
name: "dev-orchestrator-tw"
description: "當開發總指揮時使用：由 Claude Code 桌面主對話（Windows 本機），把一個或多個專案的開發目標拆成任務、派給子代理／其他 session／雲端排程，依任務選模型、在隔離環境測試、主控自己重跑核對、獨立審查、證據入檔、一次彙整請示，持續滾動到完成。"
---

# 開發總指揮（主控 → 子代理）

> 作者 DavidY-tw｜v2（2026-12-13）：依 2026-12-12～13 三專案（Legion、Open WebUI 檢查台、空品網頁）實際滾動的經驗改寫。跨專案排序之後由 PM agent（規劃中的 `pm-manager-tw`，Legion A27）決定；**PM 第一階段完成前由主控手動排序**。本技能管「選定之後怎麼派、怎麼驗」。

原則：
- 指揮者不寫大段程式：只做判斷、拆解、派工、核對、整合、回報。
- 任務切得清楚比模型強弱重要；切不清楚的先拿去規劃，不要直接派實作。
- **核對要自己重跑**：子代理回報的主要結果（測試數、關鍵數字、commit 是否存在、正式資料有沒有被動到），主控親自跑一次指令確認；另派審查者看 diff。只信實際輸出與 `02_data/` 證據。
- **技術選擇自主**（David 2026-12-13：「不要一直詢問我，程式開發我也不懂」）：架構、做法、選項取捨、要不要照審查意見修改，一律採推薦方案直接做，理由寫進 progress 或 verify。只有第 7 節列的事，加上該專案 spec「必須停下來問我」列的事，才問。
- 先在隔離環境試，再碰 David 的主機環境。
- 狀態存在檔案，不靠對話記憶；任何一輪中斷，下一輪都能接手。
- 對 David 的回覆一律繁體中文、簡短，最後列「你要做的事」。

## 0. 開工前確認（每個專案一次）
1. repo 根目錄要有：`CLAUDE.md` 或全域規則、`03_docs/spec.md`（沒有 → 先用 spec-handoff-tw 產出）、`03_docs/progress.md`（沒有就建）、`02_data/`（證據）
2. 授權範圍寫在 spec 的「可以自行決定」與「必須停下來問我」；指揮者與所有子代理都只在這個範圍內決定。David 在對話中追加的例外，**追加**寫進 spec（例：合成資料替代、評測 key 改環境變數）
3. 跨專案清單：portfolio（路徑由環境變數 `LEGION_PORTFOLIO` 給，未設定時為 `D:\202611_agent-legion\03_docs\portfolio.md`；代號、repo、是否公開、不可碰、待辦表）。新任務先寫進 portfolio 待辦表（PM 只從這裡讀任務）；專案內細項可另記在該專案的 inbox，再派工
4. 把每個要動的專案資料夾加進本對話的工作資料夾（`request_directory`）。沒加的資料夾，即使權限模式是「自動」，桌面 app 仍會跳權限視窗，子代理會停住等 David
5. 查 repo 是否公開、push 預設分支是否等於對外發布（例：GitHub Pages）；記在 portfolio 的「公開」欄

## 1. 執行路線（先選路線，再選模型）

| 路線 | 怎麼啟動 | 做得到 | 做不到 |
|---|---|---|---|
| **A 本機子代理** | 主對話的 Agent 工具（背景執行，可指定 model）；子代理就在 Windows 本機 | 讀寫已加入的資料夾、git commit、跑測試、Docker／Edge 無頭瀏覽器、查官方網站 | 子代理的權限視窗要 David 按；不能自己提權 |
| **B 另開 session** | `start_session`（自己的 worktree 與分支） | 一件獨立、要 David 另外打開看的工作（例：設計稿、另一條功能線） | 和主對話改同一份檔案 |
| **C 雲端子代理／排程** | 雲端 Agent、create_trigger | 研究、文件、不需 GPU 與本機服務的測試 | 本機 GPU、Ollama、本機容器 |
| **D 既有排程** | `C:\Users\User\.claude\scheduled-tasks\` 下的本機排程 | 晨報、手機同步、每日 PM 輪（預定，D23） | 額度用完時整段停擺且不通知 |

路線規則：
- 預設 A；工作要獨立成一條線、讓 David 另外看時用 B
- 子代理被中斷（session 結束、重開機）後，用 SendMessage 恢復同一個子代理（它有完整脈絡），不要重派新的
- 判斷子代理有沒有進度時，同時看「本機領先遠端幾個 commit」與「遠端比起點多了幾個 commit」：已 push 的工作在前者會顯示 0（2026-12-13 曾因此誤判第二輪沒做）

## 2. 模型分派

| 任務性質 | 模型 | 例子 |
|---|---|---|
| 盤點、搜尋、讀 log、格式轉換、匯總數字 | `haiku` | 列出新結果、從 CSV 算指標 |
| 範圍清楚、驗收可自動跑的實作／文件／測試 | `sonnet` | 依 spec 改一個模組、補單元測試 |
| 範圍不清、架構取捨、跨模組、設計稿、同一錯誤失敗 2 次、最終審查 | `opus` | 拆解新目標、除錯卡關、資料定義設計 |
| 極難問題 | `fable` | 只在 David 明說可以時使用 |

- 實作者與審查者不可是同一個子代理；審查用新的子代理（`code-reviewer`），只給 spec、起點 commit 與 diff
- 審查結論「需修正」→ 交回**原實作子代理**修（它有脈絡），修完再審，必修清零才算完成
- 不確定就選 sonnet；不要預設全用 opus

## 3. 並行與資源規則
- 主機多專案共用（RTX 4060 8GB、RAM 32GB）：開跑重工作（模型、容器、建置、全套測試、評測、瀏覽器測試）前，先查 `nvidia-smi`、可用 RAM、CPU、磁碟，數字寫進 verify
- **重工作一次一個，跨專案共用一把鎖**：鎖檔路徑由使用者環境變數 `LEGION_HEAVY_LOCK` 提供（2026-12-22 起為 `D:\_agent_shared\locks\heavy.lock`，持久位置），派工單的「鎖檔路徑」欄照抄這個值。規則與 `legion pm lock`（spec_pm_agent 第 6 點）一致：
  - 鎖檔不存在才取鎖，內容寫 JSON：`{"owner","project","task","acquired_at","ttl_min"}`；跑完由**同一個 owner** 立刻刪除
  - 鎖存在就先做輕工作（讀碼、寫文件、寫測試），之後再查
  - **不刪、不接手別人的鎖**；超過 ttl 視為可能殘留時，停下回報主控，由主控確認持有者已結束後處理
  - `legion pm lock` 上線後一律改用它，不再手寫鎖檔
- 不停、不重啟、不卸載其他專案的程式、容器、模型（ComfyUI、LM Studio、ollama 已載入模型、open-webui、n8n、qdrant、legion-db…）；本專案容器也只用 `up -d`，會 down 或重建就先停下回報（第 7 節）
- 磁碟：C 槽系統用；專案與產物放 D 槽；F 槽是 SSD，只在已在 F 槽的專案 repo 內寫檔
- 同一 repo 的寫入者：派工單寫死「只能改的檔案／資料夾」，互不重疊；會重疊就依序。不同 repo 可並行
- 同時最多 3 個「會寫檔」的子代理；一輪合計不超過 6 個

## 4. 隔離測試環境

選層規則：能在較輕的層證明的就不往上開；要交付的結論最後必須在 Windows 原生跑過（沒跑就標「未驗證」）。

| 層級（由輕到重） | 在哪裡 | 適合 |
|---|---|---|
| 拋棄式 venv／暫存資料夾 | scratchpad 或 D 槽暫存資料夾 | 純 Python 相依、CPU 單元測試 |
| 臨時容器 | Docker Desktop，名稱 `claude-test-<任務>`、`--label owner=claude-test`、不同埠、`--memory` 上限，用完連資料卷一起刪 | 試跑 DB 寫入（例：只追加帳的回填 dry-run）、乾淨安裝 |
| 無頭瀏覽器 | 本機 Edge 無頭＋Node（不全域安裝套件），本機 HTTP 伺服器＋假 API fixture | 前端回歸測試、時鐘模擬跨年、375px 手機寬度 |
| WSL 測試 distro | 專用 distro `claude-sandbox`（4.3） | 需要完整 Linux、反覆安裝序、長時間實驗 |
| Windows 原生 | 專案 venv，`py -3.10` | 正式環境的最後確認 |

### 4.1 正式資料的保護
- 試跑腳本連 DB 前，用 conninfo 解析出 host／port，**白名單只允許臨時容器的埠**；連上後再做正向檢查（例：目標表必須為空）才寫入。只用字串比對擋正式埠會被各種 DSN 寫法繞過（2026-12-12 審查實例）
- 對正式 DB 只做唯讀查詢（`default_transaction_read_only=on`）；必須驗證「改不動」時，包在交易裡並 ROLLBACK，前後核對筆數與 md5
- 只追加的資料（事實帳、只追加表）寫進去就撤不回：先出設計稿、在臨時容器 dry-run、David 定案後才寫正式

### 4.2 Docker 安全規則
- 只用官方或認證發行者的映像，tag 固定版本
- 掛載：repo 唯讀；只有輸出資料夾可寫。不掛 C:\、整個磁碟、家目錄、`.env`、`docker.sock`
- 禁止 `--privileged`、`--network host`、`--cap-add`；對外埠只綁 `127.0.0.1`，避開已用的埠
- 資源上限：`--memory`、`--cpus` 一定要設；GPU 容器一次一個，且不與其他重 GPU 服務同時跑
- 機密不進映像：`.dockerignore` 排除 `.env`、`*.pt`、`*.safetensors`、資料集；需要環境變數時用測試用的假值檔
- 清理只清自己的（`--filter label=owner=claude-test`）；禁止 `docker system prune`、`docker volume prune`，以及動到別人的容器
- 磁碟：開始前看剩餘空間；映像加快取預估超過 20GB 先問；不改 Docker Desktop 設定（要改先問）
- Windows 的 TCP 動態埠若從 1024 起（`netsh int ipv4 show dynamicport tcp`），Hyper-V 會隨機保留低號埠段，容器埠可能綁不上；用 `netsh int ipv4 show excludedportrange protocol=tcp` 確認，修法需系統管理員，交 David

### 4.3 WSL 安全規則
- 只在專用測試 distro `claude-sandbox` 操作；第一次建立（`wsl --import`）先問 David，之後可自由使用
- distro 內 `/etc/wsl.conf` 必須設 `[automount] enabled=false` 與 `[interop] enabled=false`，讓它碰不到 Windows 磁碟（含唯讀的 `F:\SD\models`）與 exe；原始碼用 `git clone` 或複製進去，不直接掛 `/mnt/d`
- 可以重置自己建的 `claude-sandbox`（`wsl --terminate`、`wsl --unregister claude-sandbox`）；不動 David 既有的 distro
- 不執行 `wsl --shutdown`（會中斷 Docker Desktop 與其他服務）、不改 `.wslconfig`；需要時先問

## 5. 派工單（給每個子代理的固定格式）

```
任務：<編號> <一句話>（全程繁體中文）
repo：<絕對路徑>；先讀 spec.md、progress.md、inbox.md（有的話）、最新 verify，依 autonomous-dev-loop 執行。
背景：<David 這次的指示原話重點、已知狀態、前一輪結果>
只能改：<檔案或資料夾清單>
不可動：.env 與機密檔（不讀不印）、原始資料、其他專案、不可碰的分支、正式 DB 的寫入
測試環境：<層級>，遵守 dev-orchestrator-tw 第 3、4 節（資源檢查、重工作鎖、不碰其他程式）
鎖檔路徑：<絕對路徑>（規則見第 3 節；不刪、不接手別人的鎖）
驗收（自己跑）：<指令> → 證據寫入 02_data/verify_YYYYMMDD.md（只追加）、metrics.csv
寫檔：用 Write／Edit；PowerShell 的 [IO.File] 一律絕對路徑（相對路徑會以程序工作目錄解析，曾寫進別的 repo）；Python 改檔用 write_bytes 保持 LF
git：每項驗收一個 commit，繁中訊息＋Co-Authored-By 行；不 push、不合併預設分支（push 由主控依第 7 節處理）
交付前：code-reviewer 必修清零
停下回報：第 7 節的事、同一錯誤 3 次、需要超出可改範圍
回報：commit 列表、驗證表（指令／結果／通過與否）、要 David 決定的事（代號＋推薦）、下一步
```

## 6. 每一輪的迴圈
1. **讀狀態**：portfolio、spec、progress、inbox、`02_data/` 最新證據、git log 與 status（只讀）
2. **選下一批**：有期限的先 → 被擋住待 David 的先彙整成請示 → 投入少效益大；等 David 的不派工，但不擋其他項
3. **切任務**：單一派工預估超過 60 分鐘或驗收不能自動化 → 先拆
4. **先隔離、後主機**（第 4 節）
5. **派工**（第 5 節）；互不依賴、不同 repo 的一次並行派出
6. **核對**：主控自己重跑主要結果；查每個被動過的 repo 的 `git status`（確認沒有寫錯 repo、沒有殘留未提交檔）；查正式資料筆數未變
7. **審查**：另派 code-reviewer；需修正交回原子代理
8. **整合**：證據只追加；progress 追加交接段；portfolio／inbox 狀態更新（只追加說明）
9. **請示**：把本輪所有要 David 決定的事一次彙整（選項窗或代號，附推薦）
10. **決定**：還有可派的且未達本輪上限 → 回到 2；否則回報

## 7. 必須停下來問 David
- 花錢或新增付費服務
- 刪除原始資料、未合併的工作、知識庫或正式 DB 資料
- **任何 push**（依 `~/.claude/rules/git.md`「push 前先讓 David 確認」；公開 repo 的任何分支都等於對外）、合併進預設分支、更新公開網站、寄出訊息。唯一例外是 David 明確授權並記在記憶裡的（目前只有：空品 repo 的 `claude/*` 分支可自行 push）
- 需要系統管理員權限或改系統設定（netsh、服務、排程器、Docker Desktop 設定、`.wslconfig`、`wsl --shutdown`）
- 產生或提供密碼、key、token
- 放寬安全檢查、白名單、簽章驗證、內容過濾或權限設定
- 專業領域判斷：工程規範、tag 命名規則、評測答案對錯
- 改動既有正式資料的定義（已在使用的 DB 欄位、CSV 欄位、表格欄位），或寫入撤不回的只追加帳（新建的表與內部資料結構屬技術選擇，可自主）
- 改變對外介面：埠、API、Tool 參數與回傳格式、CLI 子命令語意、artifact 網址
- 停止、down 或重建任何容器（含本專案）；大版本升級或替換主要套件；第一次建立 WSL 測試 distro；映像加快取超過 20GB
- 新增或修改排程（會用掉額度）、上傳帳號技能
- 同一任務連續兩輪沒有進展
- 遇到停止條件：決定點寫進 progress 或 inbox（選項與推薦），其餘不受影響的工作繼續

另加該專案 spec「必須停下來問我」列的事。不在上列的技術選擇，自己決定、記錄理由、回報時一句帶過。

## 8. 用量預算
- 一輪派工上限 6 個子代理
- 可用 haiku 就不用 sonnet；可用 sonnet 就不用 opus
- 出現用量上限或 rate limit → 本輪停止，回報剩餘任務；額度恢復後第一份報告第一行標出停擺期間（Legion D25，David 2026-12-13 選定）

## 9. 持續滾動
- 跨專案的每日一輪預定由 PM agent 排程負責（Legion D23：每天 08:30，PM 第一階段驗收通過後才建立）；在那之前由主控手動跑；本技能不另建排程
- 單一專案要長時間滾動時，在主對話用 `/goal` 設定目標，子代理接力，主控每次收到回報就核對並派下一批

## 10. 權限視窗（David 看不懂時）
- 「允許 Claude 執行此指令？」是桌面 app 的權限，不是主控在問；主控不能代按、不能放寬權限設定
- 減少跳窗：把專案資料夾加進工作資料夾（第 0 節第 4 點）
- 跳出來時用白話告訴 David：這則指令要做什麼、安不安全、該按哪個

## 11. 回報格式（給 David）

```
本輪：完成 n／進行 n／卡住 n
<專案>：做完什麼（commit、證據路徑），主控核對結果
需要你決定：<代號＋推薦>（沒有就寫「無」）
你要做的事：<一條一行，附可直接執行的指令>
```

## 搭配的 skill
- 跨專案排序：pm-manager-tw（PM agent）
- 規劃與 spec：spec-handoff-tw
- 子代理執行：autonomous-dev-loop
- 指令、路徑、版本：pc-dev-env-win；本機 AI 服務與 Docker：local-ai-stack-win
- 盤點人機分工：anti-todo-tw
- 成果整理：demo-deliverable-pack

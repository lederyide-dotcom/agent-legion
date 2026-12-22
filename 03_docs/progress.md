# 進度（2026-11-11 07:55）

## 已完成
- 開工查證（02_data/env_check.md）：claude 2.1.319；權限語法（docs＋實測）；排程下訂閱登入可用；Codex 未安裝
- runner 閉環、風險／安裝分級、熔斷、可重入續跑、vault、紀錄文件、證據、docx／pdf 匯出、mock demo
- 實戰 B（T-0005）：DONE，$0.1669，human_touches 0 → 02_data/sandbox_check.txt
- code-reviewer 審查：🔴 8 項已修（見下）；pytest 68 項全過；start.bat 從乾淨狀態實測通過

## 實戰 A 第三次（T-0008）：DONE
- 2026-11-11 20:46 開跑（使用者同意第三次重跑），$0.5708，human_touches 0；報告 vault/AI/reports/T-0008-report.md
- 驗收紀錄：02_data/verify_20261111.md、readonly_check.txt、autonomy.csv

## 事故 4：回灌鏈被自動領取（約 $1.68）
- 我的 tick 迴圈條件是「沒有任何進展才停」，T-0008 結案時書記官回灌 2 個後續想法到 INBOX，迴圈繼續領取，
  形成 T-0009～T-0014（深度上限 2 有生效）。5 張 DONE、T-0012 判 high 停在 WAIT_HUMAN。
- 這些是 spec「真實呼叫只在兩個實戰任務」以外的花費，未經 使用者同意。合計實戰花費約 $3.82，未超過 $5。
- 這些任務都是 readonly、目標 <target-repo-a>，前後狀態未變。
- 程式層防護（審查後補上）：真實 backend 的 tick 預設把回灌寫到 vault/AI/inbox_hold/，需 `--auto-followups` 才進 INBOX。
- 審查另指出：回灌繼承 parent 的 repo（T-0009～T-0013 內容其實在改 legion 自己卻掛在 <target-repo-a>）；
  T-0009、T-0011 報告引用了 . 下的檔案（含 .venv 設定），唯讀 executor 讀到目標 repo 以外。
  已補絕對路徑的 .env 拒讀規則；未見讀取 .env 的跡象。
- 當日預算只看 DB；DB 重建後先前花費未計入，`--daily-budget` 會低估（未修，列待決定）。

## 事故 5：legion 的呼叫出現在 ChatGPT／Codex
- 使用者截圖：ChatGPT 對話「你是指揮官，負責規劃。任務編號 T-0010…」時間 20:50，與 T-0010 planner 開始時間 20:50:38 相同。
- 查證：該次呼叫由 Claude 回答（~/.claude/projects/<target-repo-a>/4693a13b….jsonl，model claude-sonnet-5-5，6 則 assistant），
  ANTHROPIC_BASE_URL 為 api.anthropic.com，已啟用 plugin 沒有轉送 hook。
- 已確認來源（使用者截圖）：ChatGPT「設定 → 匯入 → 從 Claude Code 匯入」開著「保持匯入同步」，會把
  ~/.claude/projects 的 Claude Code 紀錄同步成 ChatGPT 對話。使用者已於 2026-11-11 關閉同步。是否耗用 Codex 額度未驗證。
- 我先前回報「legion 只用 Claude、和 ChatGPT 無關」只查了 legion 程式與 DB，沒考慮本機紀錄被其他工具讀取，說法不完整。
- 修正：每次 `claude -p` 加 `--no-session-persistence`，不再寫入 ~/.claude/projects（CLI 解析已確認接受此參數；未以真實呼叫實測）。
- 已存在的今日紀錄檔（<target-repo-a> 42 個、各 worktree／records 資料夾）未刪除，等 使用者決定。

## spec v0.5 階段 1：完成（2026-11-11 晚間）
- 03_docs/spec_v0.5.md（由草稿轉正）；驗收見 02_data/verify_20261111.md 末段
- 持久帳本、回灌防護、--verify-refs、提示存證、cancel T-0012、真實驗證不留紀錄檔（T-0015，$0.1966）
- 下一步：階段 0（target-repo-b 前置，使用者做或核准）→ 階段 2 試用

## spec v0.5 階段 0：完成（2026-11-11，使用者說「你來做」）
- <target-repo-b>（master，無遠端，未推送）：
  - 057ac36 commit telegram_bot.py 既有未提交修改（安全加固；token 由環境變數讀取，無寫死機密）
  - 1c65ed9 .gitignore 補 `.env.*`（保留 .env.example）、`*.bak*`、`tree.txt`；啟動、n8n 維運、diag 腳本納入 git（掃描命中處皆為 os.getenv 或註解）
- 驗證：`git check-ignore` 確認 .env 備份檔與 .bak 檔被排除；git status 乾淨；追蹤檔 1 → 24
- 未讀取 .env；未執行 bot、n8n、Ollama
- 階段 2 可開始，但今日帳本 $4.02 已超過每日 $2，真實任務要等明天

## 研究報告第 1 步：硬防線完成（2026-11-12）
- 既有測試只能新增、改變測試收集方式要人核准、核准綁定 diff 內容、改動範圍允許清單、同一錯誤 3 次即停、每次呼叫 agent 前檢查 STOP
- 驗收：02_data/verify_20261112.md 末段；98 passed；code-reviewer 🔴 4 項已修
- 下一步（研究報告第 2 步）：實測 deny 規則與 hook 真的會擋（需要真實呼叫，會花額度）

## 等待使用者
- T-0012（high，WAIT_HUMAN）要 answer reject／cancel 或保留
- vault 內 18 個舊檔在 20:49 被改成 CRLF（內容不變）、新增 vault/.obsidian/：疑似 Obsidian 開啟所致，未 commit、未還原
- <target-repo-a> 在 21:03:25 出現未追蹤的 AGENTS.md（Codex 工作說明），非 legion 建立，未動

## 實戰 A 第一次（T-0006）：HALT
- 2026-11-11 20:28 開跑，SPEC_REVIEW 連續退回 4 次 → retry_exceeded，花費 $0.3354，human_touches 0；目標 repo 未被修改
- 原因（系統 bug，非 agent）：
  1. planner／spec_reviewer 提示沒說明唯讀報告由 runner 寫入 vault、`legion.checks report` 是 runner 附加的白名單指令，審查者每輪都判「自相矛盾、違反白名單」
  2. 退回 PLAN 時 planner 沒拿到審查意見，等於盲改
- 修正：提示加上唯讀交付說明與白名單例外；退回意見帶回 planner；去重 planner 自抄的報告檢查；新增回歸測試（共 69 項全過）

## 實戰 A 第二次（T-0007）：HALT
- 2026-11-11 20:37 開跑（使用者同意重跑），SPEC_REVIEW 退回 4 次 → retry_exceeded，$0.4201，human_touches 0；目標 repo 未被修改
- 退回意見已正確帶回 planner（規格逐輪修正），但：
  1. 審查者沒有通過門檻，任何「建議補強」都判 revise；第 3、4 輪已無阻擋性問題
  2. 審查提示中的驗收指令清單混入 runner 附加的報告檢查，審查者每輪判為「重複／矛盾」
- 修正：審查判定標準（findings 標「必修／建議」，只有必修才 revise）；驗收指令分「規劃者提出／runner 自動附加」顯示；planner 只需修必修項、規格保持精簡；回歸測試補斷言（69 項全過）
- 同一問題（規格審查無法收斂）已修 2 次；若第三次仍不收斂，依規則停下整理
- 實戰真實花費累計約 $1.58（B 0.1669、誤領取約 0.65、smoke 0.002、T-0006 0.3354、T-0007 0.4201）

- 另：`.venv\Scripts\legion.exe` 被 Windows 應用程式控制原則擋下，改用 `python -m legion`（沒有呼叫 Claude、零成本）

## 事故紀錄（誠實揭露）
1. demo 想法檔留在共用 INBOX，被正式 tick 以真實 Claude 誤領取（T-0001～T-0004，約 $0.65）。
   已 cancel（HALT: operator_cancel）；修正：demo 結束清除 INBOX、真實 backend 跳過帶 mock 劇本的檔案、領取後封存到 AI/inbox_done/。
2. 第二次從乾淨狀態實測 start.bat 時執行了 `docker compose down -v`，連帶清掉正式 schema 的 DB 紀錄
   （T-0001～T-0005 的 tasks／task_events／agent_runs）。vault 筆記、record.md、證據檔已在 git，不受影響。
   修正：任務編號同時參考 vault 既有筆記，DB 重建不會覆蓋舊紀錄；INBOX 領取後封存，不會被重複領取。
3. 安裝清冊 DEV 列的時間最初是我估填的整點時間，後來改為檔案實際建立時間（事後補記，非安裝當下寫入）。

## 已知限制
- Bash 白名單不是硬邊界；硬邊界由 runner 承擔（VERIFY 親自執行、實際 diff 重判風險、worktree 外狀態比對、證據雜湊）
- 重試次數為 SPEC_REVIEW 退回、VERIFY 失敗、REVIEW 退回的合計
- 「官方發行頁」安裝本輪一律轉人工（比 spec 嚴格）
- 實戰 B 回灌的後續想法 fu-T-0005-1.md 暫放 vault/AI/inbox_hold/，等 使用者決定是否放回 INBOX

## 目前狀態（2026-11-12 深夜，換 session 從這裡接）
- 已完成：硬防線、依角色分配模型、軍師、戰役與 legion run；126 項測試全過
- 模型：規劃／規格審查 Opus medium，執行 Sonnet（失敗升 Opus high），交付審查 Sonnet high，書記官 Haiku，軍師 Opus high，參謀 Opus medium
- 使用者方案含 Fable（有獨立每週額度）；軍師可用 LEGION_MODEL_ADVISOR=fable 切換，尚未切換
- 未驗證：軍師、戰役、依角色分配模型都還沒有真實任務跑過
- 下一步建議：在 target-repo-b 用真實 backend 試跑一場小戰役（max_tasks 3、budget 1.5），對照 metrics 的每任務花費
## 真實戰役試跑（2026-11-13，詳見 02_data/verify_20261113.md）
- 戰役 repo-b-tests（目標 target-repo-b，max_tasks 3、budget $1.5）：T-0019 DONE（分支 legion/T-0019，42 passed，只改 telegram_bot.py 一行 CRLF 正則＋新增 tests/test_strip_code_fence.py）；參謀判定未完成，開 T-0020 補「結尾缺換行」「多重圍欄」案例，判斷合理
- T-0020 停在 WAIT_HUMAN（high 風險）：驗收指令 `git diff --exit-code -- telegram_bot.py` 被判不在白名單。原因是 risk.accept_cmd_allowed 把 `--` 當旗標先拒絕，屬 legion 誤判；未代為核准
- 花費：戰役 $0.8927（T-0019 $0.529、T-0020 $0.364），未超任何上限；比 T-0017 $0.25、T-0018 $0.17 貴 2～3 倍，主因規劃／規格審查改用 Opus
- 角色模型實測與角色表一致：規劃／規格審查／參謀 opus、執行／交付審查 sonnet、書記官 haiku；effort 未記錄（未驗證）；軍師未觸發（未驗證）
- target-repo-b 主分支與工作目錄未動；未新增 session jsonl
- 目前未達成戰役目標；多重圍欄目前會把兩個區塊合併、殘留中間圍欄，行為可議

### 下一步建議
1. 修 risk.accept_cmd_allowed：允許 git 的 `--` 分隔符（加測試），再讓使用者決定 T-0020 要 approve 或 reject 後改丟新戰役檔（base_branch: legion/T-0019）
2. ~~在 cost_ledger 記錄 effort~~（2026-11-13 已完成，見 verify_20261113.md 末段；真實呼叫套用與否未驗證）
3. 評估規劃／規格審查用 Opus 的性價比：小任務可考慮 sonnet，或讓規格審查 revise 前先比對白名單
4. 使用者檢查 legion/T-0019 後自行 merge；多重圍欄行為是否要改，由使用者決定

## 2026-11-13 戰役試跑後的狀態（新 session 從這裡接）
- 戰役 repo-b-tests：T-0019 DONE（成果在 target-repo-b 的分支 legion/T-0019，尚未 merge）；T-0020 HALT（戰役預算用完；成果只在 .worktrees/T-0020，未審查未提交，不採用）。合計 $1.51
- 已修的 bug：白名單誤判 git 的 `--`；戰役接續任務的規劃改在接續分支的 worktree；戰役剩餘額度低於 $0.05 先停。皆只經 mock 驗證
- 使用者 2026-11-13 指示「交給你自主處理」：重做 T-0020 那一步（從 legion/T-0019 接續的新戰役）、獨立驗證後把最終分支 fast-forward 合併進 target-repo-b 的 master（僅限 ff、僅限 tests/ 與 telegram_bot.py 的變更、合併後測試全過）
- 排程工作結束必須主動通知使用者（手機推播），不能只寫檔
- 詳見 02_data/verify_20261113.md
## 2026-11-13 深夜：cost_ledger 記錄 effort（雲端 session）
- 帳本新增 effort 欄，舊帳本自動補欄；mock 驗證與角色表一致。130 passed（3 項為雲端環境既有失敗）
- Windows 驗證：132 passed＋mermaid 1 項補 mmdc 後通過（等效 133 全過）；start.bat 從乾淨 worktree 實測 exit 0（6eb52f1，需設 COMPOSE_PROJECT_NAME）
- mmdc 路徑可用 LEGION_MERMAID_CLI 覆寫（Windows 實測通過）
- 下一步：下次真實戰役後用 ledger 對照 `legion models` 的 effort

## 戰役 repo-b-tests-2 與合併（2026-11-14 排程自動執行，詳見 02_data/verify_20261114.md）
- 從 legion/T-0019 接續的新戰役：T-0021 一次 DONE，$0.4507（T-0020 為 $0.9792 且 HALT）；規劃者第一次就通過規格審查、執行者一次成功——前一日修的「接續任務看不到上一任務成果」bug 在真實 backend 下確認有效
- 新增 8 個測試案例（結尾缺換行 4、多重圍欄 4），只新增不改寫；50 passed；未改 telegram_bot.py
- 已把 legion/T-0021 ff 合併進 target-repo-b 的 master（298c048→0b9d364），合併後 50 passed、工作目錄乾淨、未 push
- 無任務等使用者；jsonl 數量前後相同

### 下一步建議
1. 使用者決定多重圍欄行為是否要改（目前測試固定了「兩段被合併、中間圍欄殘留」的現狀）
2. 清理 target-repo-b 已合併的 legion/T-0017～T-0021 分支與 worktree，以及 T-0012／T-0020 的 HALT 紀錄（需使用者同意）
3. 規劃＋規格審查（Opus）占單任務花費 57%：小型 write 任務可試 sonnet 規劃，比較品質與花費
4. 在 cost_ledger 記錄 effort

## 2026-11-14 下午：人只掌舵，其餘自主完成（新 session 從這裡接）
- 交接入口：`03_docs/inbox.md`（打 `/next` 接續）。每天 08:00 排程 `legion brief` 晨報會列出：等人處理、停下、待 merge、可清理、戰役、花費
- 雲端／本機分工：雲端 session 寫程式推 `claude/…` 分支 → 本機 session 在 Windows 用臨時 worktree 驗證同一個 commit → 合併。本次已合併 claude/ecstatic-gates-ww9mp9（cost_ledger 加 effort 欄、`LEGION_MERMAID_CLI`），合併後 144 passed
- 新指令 `legion cleanup`：預設只列；`--apply` 只刪已併入 HEAD 且 worktree 乾淨的分支與 worktree。已清 target-repo-b 的 T-0017、T-0018、T-0019、T-0021；剩 legion/T-0020（未併入的舊 commit，內容已被 T-0021 取代，刪除需 David 決定）
- `legion cancel` 可收尾「HALT 但可續跑」的任務（清 return_state、保留原因）；T-0020 已用此方式收尾
- start.bat 自動用主 repo 資料夾名稱當 compose 專案名稱，worktree 內跑也沿用同一個 legion-db
- 花費分析：`02_data/cost_analysis_20261114.md`（Opus 規劃＋審查約為 sonnet 的 3.9 倍，建議小型 write 任務試 sonnet，待 David 決定）

## 2026-11-14 晚：收件匣互動頁（A11）
- David 看進度的入口：https://claude.ai/artifact/HQnSE4jubuiMQKhUAafVBd （私人；可篩選、展開、選決定後複製回覆）
- 資料流程：`03_docs/inbox.md` →（`legion inbox --out <scratchpad>/inbox.json`）→ 與 `03_docs/inbox_page.html` 一起發布
- **改了 inbox.md 就要重產並重新發布**：把 `03_docs/inbox_page.html` 複製成 scratchpad 的 `legion-inbox.html`，Artifact 工具帶 `url` 為上面的連結、`files: {"inbox.json": <路徑>}`。新 session 必須先 Artifact read 該連結才能更新
- 一定要用 `--out` 產 JSON；PowerShell 5.1 的 `>` 會轉成 UTF-16，頁面讀不到

## 2026-12-02：雙時間事實帳第一步（D21／A24）
- David 在選項窗選 A：不換執行引擎（runner 已是 DB 狀態機），改導入「只追加、記何時得知與何時成立」的事實帳；inbox／計畫圖之後改為投影
- 第一步只讀 git：`.venv\Scripts\python.exe -m legion.facts 02_data\facts_spike_20261202.json`，29 個版本逐版還原 29/29、165 筆事實、時間另用 `git show -s` 核對
- 第一欄重複、空白或以 § 開頭一律報錯（不自行編 key）；早期無節標題的 4 版補「（未分節）」
- 下一步（未做）：facts 表進 Postgres＋trigger 擋 UPDATE／DELETE、回填 task_events、文件庫日期滑桿、決策事實加「當時預期」欄
- 證據：`02_data/verify_20261202.md`

## 2026-12-02 晚：事實帳第二步（DB＋時光回放）
- DB：`facts` 表（只追加，trigger 擋 UPDATE／DELETE／TRUNCATE）；`legion facts --sync` 追加並用 DB 那份逐版還原；`legion brief` 每天追加，停住時寫在晨報
- 只讀 main（`--ref`）；分歧時不改舊帳，用 `--source <新名稱>` 另開
- `init_schema` 加 advisory lock（新 trigger 曾讓並行 init 撞上）
- 文件庫：vault.json 帶 `timeline`，頁面「時光回放」卡片 → `#asof-<n>`；驗證素材 `scripts/verify_timeline_page.py`＋`.js`
- 證據：`02_data/verify_20261202.md` 第 8 節
- 未做：決策事實的「當時預期」欄、task_events 回填；artifact 內 replaceState 未實測

## 2026-12-12：排程核對＋spec 驗收逐條重跑（詳見 02_data/verify_20261212.md）
- 排程：12/05 起晨報、手機同步大致正常；12/07–12/08 因帳號每週額度用完整段失敗（晨報缺 12/07、12/08 兩份），12/08 23:00 後自動恢復；12/10 08:00 未觸發、18:30 補跑。推播一律沒送出（Remote Control 沒開，D8）。無新 HALT／WAIT_HUMAN
- 12/04 的新同步流程（db_list → .jsonl → phone-sync → db_write）排程已照跑（補驗通過）；db_write 實際寫回仍未驗證（期間 0 筆資料）
- 補提交 11/21 找 repo 的排程產物（5ff7dd4）
- 驗證：pytest 444 passed（12/04 的 mermaid／Edge 失敗不再出現）、start.bat exit 0（compose 先 dry-run 確認不重建 legion-db）、verify_artifacts 全 OK、bench 9/9、facts 31/31（DB 169 筆）
- spec 27 條全部有證據；本輪重跑並勾選 23 條，#1（冷啟動 30 秒，要重啟 DB）與 #23–#25（實戰，要真實花費）只有 11/11 證據、未勾
- inbox A25 補註 replaceState 已在 12/03 實測（明日晨報的事實帳會因此追加 1 筆改寫，屬正常）
- 新規則：重工作前查資源並記入 verify、用 scratchpad\heavy.lock 與其他專案代理輪流、不動其他專案的容器／行程、大檔放 D 槽
- 待 David：task_events 回填（寫入只追加的 facts 表無法撤回）、決策事實「當時預期」欄（資料定義）、legion/T-0023 是否 merge（自 12/01 晨報即列待 merge）
- 下一步建議：每週額度用完時排程整段停擺且無通知 → 考慮降低手機同步頻率或在額度重置後補跑晨報（改排程屬對外介面，需 David 決定）；vault.json 已約 39 萬字，排程發布前讀檔成本漸增，可考慮只比對變更檔的雜湊

## 2026-12-12 晚：事實帳延伸（D22／A26，David D-1 B、D-5 A、D-6 A）
- 設計稿 `03_docs/design_facts_ext_20261212.md`（216708c → 752e322 → b08322b，經兩輪 code-reviewer）；試跑只在臨時容器，正式 facts 未寫入
- task_events 只追加：`db.py` DDL 加 trigger（擋 UPDATE／DELETE／TRUNCATE），正式庫以 `legion init-db` 套用；要清除外洩機密時需管理者在交易內暫停 trigger 並留紀錄。demo schema 下次 start.bat 時自動套用
- inbox 新節「決策預期對照」：E-D2～E-D21（12 事後補記、8 當時未記）＋E-D22（決定當下記下）。**之後每個 D 決策要在同一個 commit 追加 E-Dn**；只追加在各表末尾，避免其他列被記成搬移（本次 D22 先插錯位置使 D16 會被記一筆 move，已在 commit 前修正）
- 驗證：全套 468 passed、facts 34/34、docs --check、時光回放新節換表 0（詳見 verify_20261212「追加：A26」）
- 文件庫：vault.json 只在 D:\legion_design_tmp 產檔驗證、未發布、未 mark-published；由每小時排程發布
- 待確認：正式庫有 2 個殘留測試 schema（test_d936ce757e、test_7186fe9a05），來源不明、未刪（2026-12-22 後續：已查明是測試中斷殘留，David 同意後刪除，並加自動清理；見 verify_20261222 #12–#16、portfolio L6）
- 審查：code-reviewer 對 09fcdc0 必修 1（/next 證據）→ 60fb2f0 修正（inbox 規則段註明 /next 略過該節；實際 /next 技能執行未驗證）；複查必修 0。README 啟動段已補 task_events 只追加

## 2026-12-13：產品開發經理 agent 設計（side session，分支 claude/pm-agent-design-f23b5b）
- 設計稿 `03_docs/design_pm_agent.md`、第一階段 spec `03_docs/spec_pm_agent.md`；只寫文件，未改程式、排程、容器、DB
- 推薦方案 A＋：判斷放 PM 技能（Claude Code 主 session），邊界與帳放 Legion 新子命令 `legion pm`（log、snapshot、rank、resources、lock、guard、metrics、report）＋只追加表 `pm_events`；不改 Legion 狀態機
- code-reviewer 審查 0e007e7：必修 4（晨報缺口警示會天天誤報、新表只追加驗收判定不了、指標事件欄位未定義、27 條誤寫為已驗收）已修，建議 11 項中 10 項採納（inbox 登記見下一點）
- 未做：P-1～P-3 與第一階段 A 項未登記到 inbox.md——依 D22 規則 D 決策要在決定的同一個 commit 追加 E-Dn，且 inbox 改動會連動計畫圖與事實帳；於本設計分支合併進 main 的同一個 commit 在「待掌舵」追加 P-1～P-3 待決列（不加 E-Dn，David 決定時再補）與第一階段 A 項
- 等 David：P-1 排程化、P-2 技能上傳、P-3 額度外通知（設計稿第 13 節）；第一階段開工不需要這三項
- 前置：`03_docs/portfolio.md` 由主控 session 建立中；給主控的備註在設計稿第 12 節
- 複查 e91d1fa：上輪必修 4 項確認解決；新引入必修 3（報告取不到該輪排序、鎖事件無輪次、item_id 跨專案撞號）與建議 6 項已修（spec v0.3）
- 第三次複查 01f7021：必修 0；建議 5 項與小事 3 項一併修正（round_id 格式、保留代號 pm、鎖遇 DB 不可用的處理、一致性規則條數、設計稿報告檔名）

## 2026-12-13：跨專案總表與總指揮技能 v2（主控 session）
- 新增 `03_docs/portfolio.md`：legion／owui／airq 三專案，格式約定寫在檔頭（只有 `## <小寫代號>` 是專案節、欄位值不帶括號說明、待辦表 8 欄、只有 ✅ 列投入效益可填「—」）。PM agent（A27）只讀此檔；第一階段由主控維護。（inbox A27「要等主控建好 portfolio.md」→ 已建立）
- 新增 `03_docs/skills/dev-orchestrator-tw/SKILL.md`（v2）：改寫成 Claude Code 桌面主對話當總指揮；加入主控自己重跑核對、跨專案重工作鎖（規則對齊 spec_pm_agent 第 6 點：JSON、不接手別人的鎖）、正式資料保護（DSN 白名單、ROLLBACK 驗證）、權限視窗處理、TCP 動態埠排錯；第 7 節對齊全域 CLAUDE.md 與 git.md（任何 push 都問，例外只有記憶記載的空品 `claude/*`），保留原版 WSL 隔離與「放寬安全檢查要問」。三個被 PM 引用的節名未改。
- **v2 只在 repo，claude.ai 帳號技能仍是 v1，要 David 上傳才生效**（portfolio L9）。
- code-reviewer 第一次審查：必修 8 項（portfolio 5、SKILL 3）已全部修正；建議項多數已處理（README 專案結構補列、owui 漏列兩項補上、不寫 GitHub 帳號名）。
- 同日其他：空品 v3.4.0 發布（airq 00ea810，線上實測通過）；Legion main push 20 個 commit（eb39341）；David 選 D23 A、D24 A、D25 B（記錄在 claude/pm-phase1 的 inbox，待合併）；owui 3000 埠修復（owui 7391bce）。
## 2026-12-13：A27 PM agent 第一階段實作（side session，分支 claude/pm-phase1）
- D23 A／D24 A／D25 B 記入 inbox 已決定＋E-D23～E-D25（de049fd）
- `legion pm` 八個子命令＋只追加 `pm_events`＋晨報 PM 區塊＋技能草稿 `03_docs/skills/pm-manager-tw/`（f838789、67a1e19）
- portfolio 解析依主控 portfolio.md 格式約定（9d18d9d）；落差紀錄 `02_data/pm/portfolio_contract_gap.md`（b7f2b99）；main cf85822 已合入（09d083b）
- 正式庫：pm_events 套用、交易內只追加驗證並撤回；task_events 232、facts 196 不變。真實唯讀試跑 r20261213-trial1：三個 repo 前後無變化
- 技術決定（事後可推翻）：不裝 psutil 改用 ctypes（共用 venv 不加相依）、時區固定 +08:00、trigger 2 個擋 3 種操作
- code-reviewer：必修 2（取鎖後欄位檢查失敗留鎖檔、project 為 NULL 繞過 CHECK）→ f85173e 修正並已套用正式庫；複查與最終全套測試結果見 verify_20261213「追加」
- 之後：驗收通過 → 回報主控請求合併；D23 排程在驗收後建立並回報主控；D24 由 David 上傳技能

（2026-12-13 後續：David 選「主控建、David 核准」，主控以 create_scheduled_task 建立 legion-pm-daily，cron 30 8 * * *，app 分散延遲後實際約 08:43；權限模式未隨排程保存，執行時用 app 預設模式）

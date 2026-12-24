# 專案總表（portfolio）

> 作者 DavidY-tw（AI 維護）｜第一階段由主控 session 維護，PM agent 只讀（`03_docs/design_pm_agent.md` 2.2、2.3）；2026-12-22 起 PM 每輪對帳時可改待辦的狀態欄並在依據欄追加後續說明（排程提示 2.6）

### 格式約定（PM 解析依此，改格式要同步改解析器）
- 只有符合 `^## [a-z0-9-]+$` 的標題才是專案節；其他標題（如本節）用 `###` 以上或 `#`。
- 專案節內先列「- 欄位：值」（全形冒號），值不含括號說明；說明一律寫在對應的「…說明」欄位。必填：`repo`（絕對路徑）。其餘缺漏依設計稿 2.3 的預設處理。
- `公開`：只能是「是」或「否」。是＝push 任何分支都等於對外（公開 repo），或 push 預設分支會更新公開網站。
- `不可碰`：半形逗號＋空白分隔的分支名或絕對路徑，分支可用 `*` 萬用字元；沒有寫「無」。
- `最後更新`：YYYY-MM-DD，待辦表有變動就更新。
- 待辦表欄位固定：`編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據`
  - 狀態：⏳ 待做｜🔄 進行中｜⛔ 被擋｜✅ 完成（完成列保留，只追加後續說明）
  - 期限：YYYY-MM-DD 或「—」
  - 等誰：AI｜David｜外部
  - 投入：S（<1 小時）／M（半天內）／L（更久）；效益：H／M／L。只有 ✅ 列可填「—」
- 只追加：已寫下的列不改原句，變化寫成「（YYYY-MM-DD 後續：…）」；狀態、期限欄可以改，改了在依據欄補一句。

## legion
- 名稱：Legion 自主開發代理系統
- repo：D:\202611_agent-legion
- 預設分支：main
- 公開：是
- 公開說明：GitHub 公開 repo（2026-12-13 以 `gh repo view` 查得 PUBLIC）
- 目前目標：把 2026-12-12～13 的「總指揮＋子代理」做法正式化成 PM agent（A27 第一階段）
- 不可碰：claude/pm-agent-design-*, claude/pm-phase1, legion/T-*, legion/D-*
- 不可碰說明：PM session 的工作分支由該 session 自己處理，合併前回報主控；legion/* 是 Legion runner 的任務分支
- 最後更新：2026-12-13

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| L1 | A27 PM agent 第一階段實作（legion pm 子命令、pm_events、指標、晨報接上） | ✅ | — | AI | L | H | `03_docs/spec_pm_agent.md`；PM session 在 claude/pm-phase1 實作中（inbox A27 待該分支合併後更新）（2026-12-23 後續：PM 對帳，證據 claude/pm-phase1 合併 commit b538c40、legion 02_data/verify_20261213.md 17 項通過） |
| L2 | D23：第一階段驗收後建立每天 08:30 PM 排程 | ✅ | — | AI | S | M | David 2026-12-13 主控對話選項窗選 A；紀錄在 claude/pm-phase1 的 inbox D23／E-D23（待合併進 main）（2026-12-20 後續：排程 legion-pm-daily 已建立；12/14、12/15 沒有留下輪次，12/16 起每天約 08:43 執行，報告 vault/AI/reports/pm-2026-12-16-* 至 pm-2026-12-20-*） |
| L3 | D24：第一階段驗收後上傳 pm-manager-tw 帳號技能 | ⏳ | — | David | S | M | 同上 D24／E-D24（David 選 A，上傳由 David 在 claude.ai 做） |
| L4 | D25：額度用完停擺時，恢復後第一份報告第一行標出缺口並補報 | ✅ | — | AI | S | M | 同上 D25／E-D25（David 選 B，不另加通知）（2026-12-20 後續：已寫進排程提示，每份報告第一行標示距上一輪時間與缺口，12/16 報告第一行實際標出 12/14、12/15 停擺約 70 小時並補報期間變化） |
| L5 | 跨代理重工作鎖從 session 暫存區搬到持久位置，改 JSON 內容並設 `LEGION_HEAVY_LOCK`，與 `legion pm lock` 統一成一套 | ✅ | — | AI | S | M | 設計稿第 12 節第 1 點、spec_pm_agent 第 6 點（2026-12-22 後續：鎖檔搬到 `D:\_agent_shared\locks\heavy.lock`，使用者環境變數 `LEGION_HEAVY_LOCK` 已設；排程、pm-manager-tw、dev-orchestrator-tw 已改；實測取鎖／二次取鎖被擋／他人代放被擋／放鎖，`02_data/verify_20261222.md` #11） |
| L6 | 正式 DB 有 2 個來源不明的 test_ schema（test_d936ce757e、test_7186fe9a05），查來源；刪除要問 David | ✅ | — | AI | S | L | `02_data/verify_20261212.md` A26 段落（2026-12-22 後續：來源已查明＝測試被中斷時沒跑到清理，內容都是 test_vault_record 的「recorded task」；另多 2 個（12/22 主控中斷的那次）。刪除 4 個殘留 schema 待 David 同意，`02_data/verify_20261222.md` #12）（2026-12-22 後續：David 選「刪掉並防止再發生」；4 個已刪，conftest 改帶時間命名並在每次測試開始時清超過 1 天的殘留，全套 590 passed，`02_data/verify_20261222.md` #13–#16） |
| L7 | legion/T-0023 要不要 merge（晨報自 12/01 起列著） | ⏳ | — | David | S | L | `02_data/verify_20261212.md` 第 1 節（排程核對）待 merge 列 |
| L8 | D8 推播：離開電腦時測手機是否收到 | ⏳ | — | David | S | L | inbox D8 |
| L9 | dev-orchestrator-tw v2 上傳到 claude.ai（repo 內 `03_docs/skills/dev-orchestrator-tw/SKILL.md`；帳號技能目前仍是 v1） | ⏳ | — | David | S | M | 2026-12-13 主控更新 |
| L10 | 正式 Claude 呼叫的實戰 #23–#25 重跑 | ✅ | — | David | — | — | 2026-12-12 David 決定沿用 11/11 證據，不重跑（`02_data/verify_20261212.md` 冷啟動段） |

## owui
- 名稱：Open WebUI 水處理儀控工程文件問答檢查台
- repo：D:\01_Workflow\local-ai-agent
- 預設分支：main
- 公開：是
- 公開說明：GitHub 公開 repo（2026-12-13 查得 PUBLIC）；真實案場文件不得進 git
- 目前目標：用合成案場 SYN01 跑通知識庫、評測與 Tool 驗證；之後換真實文件
- 不可碰：D:\local-ai-agent\open-webui, feat/owui-rag-eval
- 不可碰說明：服務資料夾不直接寫 webui.db／Chroma；feat/owui-rag-eval 等 David 決定 PR #1
- 最後更新：2026-12-13

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| O1 | 修 3000 埠：系統管理員跑兩行 netsh 把 TCP 動態埠改回 49152 起，再重啟 winnat 或重開機 | ✅ | — | David | — | — | 2026-12-13 完成：health 200、只綁 127.0.0.1:3000（owui `02_data/verify_20261212.md` 追加節，7391bce） |
| O2 | 在 UI 建評測專用 key，設成使用者環境變數 OWUI_API_KEY | ✅ | — | David | — | — | spec 例外（2026-12-13，e92924b）（2026-12-13 後續：David 已設定；主控以 `GET /api/models` 驗證 200，未顯示 key） |
| O3 | 建知識庫「案場-SYN01」、跑合成 baseline 與 bge-m3 對照，各連跑 2 次 | 🔄 | — | AI | M | H | 被 O2 擋（2026-12-13 後續：O2 完成，已派子代理） |
| O4 | 用 SYN01 乾淨版與注入版在 open-webui 容器內呼叫已安裝 Tool，與 pytest 期望比對 | 🔄 | — | AI | M | M | 2026-12-13 已派子代理；spec #32 要求的「透過 API 呼叫」另需 O2 |
| O5 | 建知識庫腳本改成先上傳再建庫（避免留空知識庫） | ✅ | — | AI | S | M | owui verify_20261212 審查未處理項；2026-12-13 已派子代理（2026-12-23 後續：PM 對帳，證據 ea1bf5f（在 origin/main）、owui 02_data/verify_20261213.md O5 離線 9 項通過，O3 實建庫時照新流程執行） |
| O6 | 審 37 題合成評測 `D:\local-ai-agent\_review\syn01_eval_review_37.md` | ⏳ | — | David | M | M | 評測答案對錯屬專業判斷 |
| O7 | 審 11 題公開語料 triage `D:\local-ai-agent\_review\eval_review_triage_11.md` | ⏳ | — | David | M | M | owui `03_docs/progress.md`「卡在 David」第 1 項 |
| O8 | 決定是否採用 bge-m3、tag 命名規則 | ⏳ | — | David | S | M | owui progress.md「卡在 David」第 3 項 |
| O9 | PR #1：feat/owui-rag-eval 是否 push 並合併（公開 repo，push 要問） | ⏳ | — | David | S | M | owui progress.md「卡在 David」第 4 項 |
| O10 | 提供真實案場文件 | ⏳ | — | David | L | H | owui spec A1 |

## airq
- 名稱：TWIoT PM2.5 空品監測網頁
- repo：F:\git-air-quality-monitor
- 預設分支：main
- 公開：是
- 公開說明：GitHub 公開 repo；push main＝更新 GitHub Pages 公開網站；`claude/*` 分支 AI 可自行 push（記憶 feedback-push-scope）
- 目前目標：v3.4.0 已上線；維持資料正確與每年節日更新
- 不可碰：gh-pages
- 不可碰說明：gh-pages 分支不由 AI 改動；claude/optimize-2027 已完成並合併，可續用
- 最後更新：2026-12-13

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| Q1 | v3.3.0／v3.4.0 開發（過期標示、跨年、效能、安全、自動同步、節氣演算法、假日工具） | ✅ | — | AI | — | — | 2026-12-13 發布 00ea810，線上實測 10,983 站、console error 0（airq claude/optimize-2027 的 `02_data/verify_20261213.md` 追加節，66137eb，尚未進 main） |
| Q2 | 手機實機看一次、試定位按鈕 | ✅ | — | David | — | — | 無頭瀏覽器無法授權定位（2026-12-13 後續：主控 375px 假定位代驗通過；David 實機確認跳授權、地圖移到所在位置，airq claude/optimize-2027 e79555c） |
| Q3 | 人事總處公布下一年辦公日曆後跑 `tools/update-holidays.mjs` 補 2028 國定假日 | ⏳ | 2027-07-31 | AI | S | H | airq README 年度維護（6 月未公布則 7 月再跑） |
| Q4 | 資料源自 2026-12-10 05:34 起停更；觀察是否恢復，必要時找替代資料源 | ✅ | — | 外部 | S | H | 2026-12-13 線上實測顯示過期警示（2026-12-13 後續：16:20 再查 STA 抽樣測站，最新仍是 2026-12-09T21:20Z；替代資料源如環境部 aqx_p_432 需申請 API key，屬 David 決定）（2026-12-15 後續：colife 仍停在 2026-12-09T21:34Z，10,983 站 24 小時內更新 0；David 同意混合做法，airq 本機分支 claude/moenv-fallback 87d4566 完成 v3.5.0 國家測站圖層，102/102 通過，未 push；等 David 申請 key 並設 repo secret MOENV_API_KEY 後實測與上線）（2026-12-16 後續：David 設好 secret，真實 84 站驗證通過；v3.5.0 連同跨年倒數煙火上線 main fcdeeaf；workflow 手動執行成功，線上顯示 84 個國家測站；每小時排程待觀察；airq claude/newyear-fireworks 的 `02_data/verify_20261216.md`）（2026-12-16 22:40 後續：查到民生公共物聯網計畫 2025 年底結束、資料服務原只保證到 2026-12-01（第三方轉述，官網憑證過期無法核對），找不到移轉新平台；David 決定暫時以環境部國家測站為即時資料來源；本機排程 airq-colife-watch 每小時 08–23 檢查 colife，恢復時推播並自停）（2026-12-17 後續：colife 17:00 起改回 HTTP 500，網站狀態列改說明顯示國家測站，main 9b8a363；GitHub 每小時排程 22 小時只跑 3 次，改每 20 分鐘 main c873179；David 曾問能否按更新直接抓，因 CORS 只允許 data.moenv.gov.tw 加上 key 不能進網頁而不可行，David 選維持排程，不新增 Cloudflare 轉接）（2026-12-24 後續：PM 對帳，證據 fcdeeaf、b575669（替代資料源與備援觸發在 main）；colife 已恢復，airq-colife-watch result.md 記 12/22 21:34 恢復並停用，12/24 08:47 唯讀複查 10,983 站中 9,073 站 1 小時內有更新） |
| Q5 | 本機 gh 帳號對此 repo 無協作權限，無法用 gh 開 PR；分支差異改用 GitHub compare 連結 | ✅ | — | David | S | L | 2026-12-13 主控執行 `gh pr create` 回「must be a collaborator」（主控對話紀錄）（2026-12-20 後續：David 加 lederyide-dotcom 為 Write 協作者，gh 權限 push true，已開 PR #1 claude/ci-tests） |

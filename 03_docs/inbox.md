# 任務收件匣（/next 從這裡接）

分工原則（David 2026-11-14：「人只負責掌舵，其他依建議自主持續完成」）：
- **掌舵（David）**：定目標與範圍、花真錢、刪除未合併的工作或原始資料、碰機密或對外服務、改預設模型或風險規則
- **其餘由 Claude Code 自主完成**：實作、驗證、合併已驗證的分支、整理清單、寫證據；完成後在晨報或回報中告知

規則：`/next` 由上而下找第一個狀態不是 ✅ 的列；負責人是 David 的不代做；blocked 的跳過並說明原因。
完成時狀態改 ✅＋日期，證據欄填檔案路徑或 commit。交接細節見 `03_docs/progress.md`。
紀錄只追加（2026-11-19 David「時間脈絡控制規範」）：已寫下的決定與結果不改原句，後來的變更寫成「（YYYY-MM-DD 後續：…，見 X）」；回顧舊決策時分「當時可知」與「後來才知道」。
「決策預期對照」節不是任務，`/next` 略過；每個 D 決策在決定的同一個 commit 於該節表尾追加一列 E-Dn 記下當時預期（2026-12-12 D22）。

狀態：⏳ 待做｜⛔ blocked｜✅ 完成

## 待掌舵（David）

| # | 決定什麼 | 建議 | 依據 |
|---|---|---|---|
| D1 | 水利計算函式庫戰役的範圍：哪些公式或規範、放哪個 repo（2026-11-14 David：之後再說） | 先做曼寧公式＋管渠滿管／非滿管水力，以教科書例題當驗收 | 回覆後 Claude Code 寫戰役任務檔 |

## 已決定（2026-11-14 David 從互動頁回覆）

| # | 決定 | 執行結果 | 證據 |
|---|---|---|---|
| D2 | 小型 write 任務的規劃＋規格審查試用 sonnet，跑 2～3 個任務再比較 | 第 1 個（T-0022）：規劃便宜但規格和守門規則衝突，全任務 $0.85；已補提示（A13），再試 1～2 個才下結論 | `02_data/cost_analysis_20261114.md` |
| D3 | `strip_code_fence` 多重圍欄維持現狀 | 結案 | target-repo-b `tests/test_strip_code_fence.py` |
| D4 | 刪除 target-repo-b 的 `legion/T-0020` | ✅ 已移除 worktree 並 `git branch -D`（原 aec50ea）；master 不變 0b9d364 | `02_data/verify_20261114.md` 第 13 節 |
| D5 | `legion/T-0015` 封存不合併 | ✅ 未提交變更 commit 成 f1a2f9b，分支改名 `archive/legion-T-0015`，worktree 已移除 | 同上 |
| D6 | deny 規則與 hook 實測等真實任務時順便驗 | 延後，不單獨花費 | spec v0.5 |
| D7 | inbox_hold 依分流建議 | ✅ 0017-2、0019-1、0019-2 封存到 `vault/AI/inbox_done/archived-D7__*`；0018-1 放行（A12）；0016-2 低優先留在 hold；0016-1 改列 D10 | 下方分流表 |
| D9 | 對進行中的任務 cancel 維持兩段式 | 結案；README 已寫明 | README HALT 列 |
| D11 | T-0022 閘門核准＋第 17 行只追加元素的例外（「依你建議」） | ✅ 手動驗證後合併；守門規則本身不改 | `02_data/verify_20261114.md` 第 14 節 |
| D12 | 公開版授權採方案 A：程式碼 PolyForm Noncommercial 1.0.0＋文件 CC BY-NC-SA 4.0 | 記錄決定；NOTICE 先加 `Required Notice:` 行；公開時才切換 LICENSE | `03_docs/public_release_license.md` |
| D13 | 刪除「漢華 I&C」字眼；凍結提案一併更新並改鎖定雜湊（選項窗同意）；推送 | ✅ legion 本來就沒有；water-bim 已刪並推到 `win/remove-org-name`（1099621，含凍結提案與測試雜湊更新，CI 測試集 234 OK）；剩 tests.yml 與 skill（D14） | `02_data/verify_20261114.md` 第 16 節 |
| D8 | 推播：等離開電腦時再測一次手機有沒有收到（桌面 app 開著時推播會被壓下）；Telegram 第 2 層看測試結果再說 | ⏳ David 離開電腦時測試 | — |
| D14 | 「漢華 I&C」最後兩處：water-bim `tests.yml` 第 1 行、anti-todo-tw skill | ✅ David 已改（7935ef7）；其餘 main 上的「漢華」併入 D15 的 `win/author-davidy-tw` 一起處理 | water-bim 分支 `win/author-davidy-tw` |
| D10 | T-0016 報告機密處理抽查：Claude 代查後結案（選項窗） | ✅ 3.4 無機密片段，22 處引用以當時版本核對相符；hold 檔移到 `vault/AI/inbox_done/D10__fu-T-0016-1.md` | `02_data/verify_20261114.md` 第 19 節 |
| D15 | 作者名統一為 DavidY-tw、不放本名；legion＋water-bim 都改（選項窗） | ✅ legion 全改並加防呆測試；water-bim 268 檔改完推到 `win/author-davidy-tw`（ef92c4a，485 項測試 OK）。剩：`tests.yml` 第 1 行「DavidY」→「DavidY-tw」需 David 網頁改；分支合進 main 依 water-bim 流程 | `02_data/verify_20261114.md` 第 20 節 |
| D17 | 手機丟想法：每小時 08–23 同步、同步後自動 `legion run`、白名單 sandbox＋legion；手機來源改 legion 自己的 write 任務風險維持 mid（選項窗 A／A／A，後續 B） | ✅ 2026-11-17 已實作（d2a913e）；mid＝守門只通知、成果留分支不自動合併 | `02_data/verify_20261117.md` 第 4 節 |
| D18 | `legion scout`：找有價值的 GitHub repo，不只看星數（David 選 A）。待確認：某類整類沒資料時（目前「動能」因 GitHub 不給 stargazers 清單而全部量不到），該類權重按比例分給其他類，而不是記 0 分 | ✅ 2026-11-18 David 選 A（分給其他類），維持現行實作（97b1093） | `02_data/verify_20261117.md` 第 5 節 |
| D19 | 手機想法投遞頁加「找 repo」入口（David 選 A）：關鍵字＋語言 → 排程第一次同步跑 `legion scout`，前 10 名寫回同一頁，完整報告在文件庫 | ✅ 2026-11-18 已實作；每小時最多 2 個 | `02_data/verify_20261118.md` |
| D20 | 成品整併（選項窗 A／A／A／A）：收件匣頁併入文件庫、文件庫由排程自動發布、Obsidian 儀表＋計畫合成總覽、刪 2 個停用排程 | ✅ 2026-11-18 已實作（A23） | `02_data/verify_20261118.md` 第 3 節 |
| D21 | 截然不同的架構觀念（2026-12-02 選項窗 A）：先導入雙時間事實帳（只追加、記「何時得知」與「何時成立」，inbox／計畫圖改為投影），不換執行引擎；第一步只從 git 歷史重建 inbox 並逐版本比對 | ✅ 2026-12-02 第一步通過（A24）；寫入資料庫與日期滑桿待下一步 | `02_data/verify_20261202.md` |
| D16 | 「頂尖作法提案」做成技能（選項：A 做） | ✅ 2026-11-15 David 已上傳到 claude.ai（帳號技能 frontier-proposal-tw）；本 session 的技能清單要新開 session 才會出現 | `03_docs/skills/frontier-proposal-tw/SKILL.md` |
| D22 | 事實帳延伸（2026-12-12 選項窗 D-1 B、D-5 A、D-6 A）：task_events 原表加只追加 trigger，不回填 facts；inbox 新增「決策預期對照」節，舊決策 12 個取當時建議欄標事後補記、8 個標當時未記，之後每個決策在同一個 commit 記下當時預期 | ✅ 2026-12-12 已實作（A26） | `03_docs/design_facts_ext_20261212.md`；b08322b |
| D23 | PM agent 排程化（設計稿 P-1；2026-12-13 選項窗 A，主控 session 轉達）：每天 1 輪 08:30 | 第一階段（A27）驗收通過後才建立排程，建立時回報主控 | `03_docs/design_pm_agent.md` 第 13 節 |
| D24 | PM 技能上傳成 claude.ai 帳號技能（P-2；2026-12-13 選項窗 A，主控轉達）：第一階段驗收通過後上傳 `pm-manager-tw`，上傳由 David 在 claude.ai 做 | 等 A27 驗收；技能草稿在 `03_docs/skills/pm-manager-tw/` | 同上 |
| D25 | 額度外通知（P-3；2026-12-13 選項窗 B，主控轉達）：不另加通知，額度恢復後的晨報／輪次報告第一行標缺口並補報 | 不需額外實作；第一階段只計算缺口，警示待 D23 排程啟用後設 `LEGION_PM_EXPECTED_INTERVAL_H` | 同上 |

## Claude Code 可自主做

| # | 任務 | 狀態 | 完成條件 | 證據 |
|---|---|---|---|---|
| A1 | 查 repo-b-tests-2 排程戰役結果 | ✅ 2026-11-14 | 親自核對合併與測試 | `02_data/verify_20261114.md` |
| A2 | 查每日晨報排程 | ✅ 2026-11-14 | 08:07 成功產生 | `vault/AI/reports/brief-2026-11-14.md` |
| A3 | 合併雲端分支 claude/ecstatic-gates-ww9mp9 | ✅ 2026-11-14 | 合併後 144 passed | commit 467f256 |
| A4 | `legion cleanup`（只刪已併入且乾淨的） | ✅ 2026-11-14 | 10 項反例測試；已清 T-0017／18／19／21 | `02_data/verify_20261114.md` 第 8～9 節 |
| A5 | 晨報列出「可清理」 | ✅ 2026-11-14 | test_brief | 同上 |
| A6 | `legion cancel` 收尾可續跑的 HALT；T-0020 已收尾 | ✅ 2026-11-14 | tests/test_cancel_halted.py | 同上第 10 節 |
| A7 | start.bat 固定 compose 專案名稱 | ✅ 2026-11-14 | 主目錄與 worktree 都解析成同一名稱 | 同上第 10 節 |
| A8 | 花費分析：Opus 規劃＋審查占比 | ✅ 2026-11-14 | 數字取自帳本 | `02_data/cost_analysis_20261114.md` |
| A9 | 範圍驗收自動化：runner 產生「變更範圍」證據（相對起點 commit、含已 commit 與未追蹤新檔）；驗收後才出現的範圍外檔案停下等核准，核准以路徑為單位；規劃者提示不必再寫範圍指令 | ✅ 2026-11-14 | 5 項測試；code-reviewer 必修 1 項已修；相關 6 個想法檔已封存到 `vault/AI/inbox_done/resolved-A9__*` | `tests/test_scope_check.py`、`02_data/verify_20261114.md` 第 11 節 |
| A10 | progress.md 交接段落 | ✅ 2026-11-14 | 新 session 只讀 progress.md 即可接手 | `03_docs/progress.md` 最後一段 |
| A11 | 收件匣互動頁：`legion inbox` 把本檔表格轉 JSON，頁面讀它顯示；改本檔後重產並重新發布（連結不變） | ✅ 2026-11-14 | 12 項測試；code-reviewer 必修 2 項已修；本機實測頁面 27 列與本檔一致 | `tests/test_inbox.py`、`03_docs/inbox_page.html`、`02_data/verify_20261114.md` 第 12 節 |
| A12 | 依 D2＋D7 跑 fu-T-0018-1（T-0022）：safe_workspace_path 補邊界測試，sonnet 規劃＋規格審查（D2 第 1 個試跑） | ✅ 2026-11-14 | David 核准閘門與第 17 行例外（D11）；手動驗證後 ff 合併進 target-repo-b master 24c090c（53 passed） | `02_data/verify_20261114.md` 第 14 節、`02_data/cost_analysis_20261114.md` 補充 |
| A13 | 規劃提示補「既有測試只增不減以行為單位」：新案例寫新行或新測試函式（T-0022 根因） | ✅ 2026-11-14 | `tests/test_scope_check.py` 5 passed | `src/legion/prompts.py` write_scope_note |
| A14 | 作者權益：LICENSE（保留所有權利＋署名不得移除）、NOTICE、CITATION.cff、分享與引用規範；作者與 GitHub 出處內建在 `legion --version`、套件中繼資料、開發紀錄與晨報頁尾、互動頁 | ✅ 2026-11-14 | 全套 166 passed；code-reviewer 必修 1 項已修 | `02_data/verify_20261114.md` 第 15 節、`03_docs/sharing_and_citation.md` |
| A15 | README 覆蓋測試：角色、狀態、子命令、LEGION_* 環境變數逐段比對（起因：README 漏寫軍師）；全域 code-reviewer 加文件同步檢查並試跑 | ✅ 2026-11-14 | 舊 README 會讓測試失敗；全套 272 passed | `02_data/verify_20261114.md` 第 17、18 節；5ff052c、8d5f756 |
| A16 | 流程圖與儀表單一來源：README、Obsidian 流程.md／流程.canvas／儀表.base 由 diagrams.py 產生並補齊實際路徑；`legion docs` 同步 | ✅ 2026-11-15 | 全套 293 passed；mermaid 轉圖目視正常；Obsidian 顯示待 David 桌機確認 | `02_data/verify_20261114.md` 第 21 節 |
| A17 | 手機文件庫互動頁：vault 報告、紀錄、待決事項匯出（遮蔽疑似機密）＋`03_docs/vault_page.html` | ✅ 2026-11-15 | 77 份文件、遮蔽 0 筆 | `02_data/verify_20261114.md` 第 21 節 |
| A18 | 動態流程與儀表：GitHub README 與 Obsidian 共用動態 SVG（連線流動＋重播 T-0022＋KPI 卡），`legion docs` 產生、晨報更新 KPI 卡 | ✅ 2026-11-15 | 瀏覽器實測動畫時間窗與實線流動；全套 301 passed；GitHub 與 Obsidian 實際播放待確認 | `02_data/verify_20261114.md` 第 22 節 |
| A19 | 評測基準 `legion bench`：8 道固定題目驗證閉環控制邏輯（mock），儀表畫趨勢 | ✅ 2026-11-15 | 8/8；三個變異測試都會失敗（刪檔規則、執行後範圍檢查、守門放行 high） | `02_data/verify_20261115.md` 第 1 節；6963955 |
| A20 | 改檔防護四層：.gitattributes LF、產生器寫 LF、Claude hook 寫檔當下檢查、git pre-commit；14 檔換行一次統一 | ✅ 2026-11-15 | 探測檔（CRLF、斷行字串）被 hook 與 pre-commit 都擋下 | `02_data/verify_20261115.md` 第 2 節；2ca4f0e、e3b4566 |
| A21 | 想法入口 `legion idea`＋需求釐清（規劃者先問、附預設答案、閒置採用預設；`legion clarify`） | ✅ 2026-11-17 | 13 項測試；評測 9/9；全套 331 passed；真實 Claude 提問品質未驗證 | `02_data/verify_20261117.md` 第 1 節；`03_docs/spec_clarify.md` |
| A22 | 計畫動態圖（David 選 A）：本檔產生 `plan.svg`，README、Obsidian `AI/計畫.md`、手機文件庫共用；`legion docs --plan`／`legion brief` 重產，`docs --check` 擋過期（2026-11-18 後續：`AI/計畫.md` 已併入 `AI/總覽.md`、原檔改為轉址，見 A23） | ✅ 2026-11-18 | 瀏覽器 375px 與動畫時間窗實測；GitHub 與 Obsidian 實際播放待確認 | `02_data/verify_20261118.md` 第 2 節 |
| A23 | 成品整併（D20）：收件匣頁停用、inbox 全表併入文件庫「總覽」；排程每小時有變更才發布文件庫（發布成功才記帳）；Obsidian 儀表＋計畫合成 `AI/總覽.md`；刪 2 個舊一次性排程 | ✅ 2026-11-18 | 375px 抽查 8 份文件無橫向捲動；CHANGED／漏發重發測試；排程實際發布待下一輪確認 | `02_data/verify_20261118.md` 第 3 節 |
| A24 | 事實帳第一步（D21）：`python -m legion.facts` 從 inbox.md 的 git 歷史建出只追加事實（assert／revise／move／retract，記 commit 時間；成立時間一律標未知），`asof` 投影回表格 | ✅ 2026-12-02 | 29 個版本逐版還原 29/29、3 個日期抽查相同；6 項測試 | `02_data/verify_20261202.md`、`02_data/facts_spike_20261202.json` |
| A25 | 事實帳第二步（D21，David「做第二步」）：`facts` 表只追加（trigger 擋改刪）、`legion facts --sync`、晨報每天追加；只讀 main；文件庫「時光回放」滑桿 | ✅ 2026-12-02 | 頁面 30 版逐格比對 0 不符、375px 無橫向捲動；並行 init 加鎖後 0/60；artifact 內 replaceState 未驗證（2026-12-12 後續：已於 2026-12-03 在 claude.ai 實測生效，見 `02_data/verify_20261203.md` 第 5 節） | `02_data/verify_20261202.md` 第 8 節 |
| A26 | 事實帳延伸（D22）：task_events 只追加 trigger（擋 UPDATE／DELETE／TRUNCATE，套用正式庫）、inbox「決策預期對照」節（E-Dn） | ✅ 2026-12-12 | 全套 pytest 通過；正式庫 task_events 套用前後 232 筆不變且改刪被擋；`legion facts` 逐版還原全數相同；`legion docs --check` 通過；時光回放新節換表 0 | `02_data/verify_20261212.md`「追加：A26」；49bf99b、87f255d、e6d2e63 |
| A27 | PM agent 第一階段：`legion pm`（log、snapshot、rank、resources、lock、guard、metrics、report）＋只追加 `pm_events`＋晨報 pm 區塊＋技能草稿；建議分支 `claude/pm-phase1` | ✅ | `03_docs/spec_pm_agent.md` 驗收標準全數通過；快照、排序、防寫錯專案檢查與真實試跑要等主控 session 建好 `03_docs/portfolio.md`，其餘先做 | 2026-12-13 claude/pm-phase1 e96d303：全套 584 passed、code-reviewer 必修 0、正式庫只追加驗證、真實唯讀試跑通過（`02_data/verify_20261213.md`）；待主控同意合併 |

## inbox_hold 分流建議（給 D7）

| 想法檔 | 建議 | 理由 |
|---|---|---|
| fu-T-0001-1、fu-T-0005-1、fu-T-0015-1、fu-T-0018-2、fu-T-0021-1 | ✅ 已由 A9 解決並封存 | 範圍驗收在 commit 後輸出為空、看不到未追蹤檔 |
| fu-T-0021-2（-k 預期收集筆數） | ✅ 已封存 | pytest 收集 0 筆時 exit 5，驗收本來就會失敗 |
| fu-T-0018-1（safe_workspace_path 邊界測試） | ✅ D7 放行 → A12 | 補 `NUL .log` 等邊界，真實安全價值；花費需 D 同意 |
| fu-T-0016-1（人工抽查 T-0016 報告機密處理） | ✅ 已決定：改列 D10（之後再說） | 涉及機密判斷，留給人 |
| fu-T-0016-2（報告內容檢查） | ✅ 已決定：低優先，留在 hold | 目前 `--verify-refs` 已擋最大風險 |
| fu-T-0017-2（legion 測試 sys.path） | ✅ 已封存（D7） | 全套測試穩定通過，沒有實際問題 |
| fu-T-0019-1（移除未使用 import） | ✅ 已封存（D7） | T-0020 試過，runner 禁止刪既有測試行；價值低 |
| fu-T-0019-2（diff 驗收與 parametrize id） | ✅ 已封存（D7） | 已由 T-0021 涵蓋 |

## 決策預期對照

2026-12-12 起（David D-5 A、D-6 A，見 `03_docs/design_facts_ext_20261212.md`）：每個 D 決策在決定的同一個 commit 於本節追加一列 `E-Dn`，記下當時預期，之後和「已決定」表的執行結果對照。只追加、不改原句。
舊決策：git 歷史中「待掌舵」表當時的「建議」欄記下時間早於結果者，原文補記並標「事後補記（來源 commit）」；查不到的標「當時未記」，不事後回想補寫。建議是 Claude 當時的建議，不等於 David 的預期。
「來源 commit」＝結果首次出現前，該 D 列最後一次被寫入（含改寫）的 commit，不一定是建議文字第一次出現的 commit（例：E-D7、E-D8 對應的 D 列在 0342d1a 就已存在，之後才被改寫）。
「結果首次出現」＝該 D 列首次出現在「已決定」表且執行結果欄非空白；「之後再說」等延後回覆不算結果（例：E-D10 的建議與延後回覆寫在同一個 commit 1346830）。

| # | 決策 | 當時預期 | 記下日期 |
|---|---|---|---|
| E-D2 | D2 | 事後補記（來源 0342d1a 當時「建議」欄）：試跑 2～3 個任務再比較（預估每任務省約 $0.19） | 2026-12-12 |
| E-D3 | D3 | 事後補記（來源 0342d1a 當時「建議」欄）：維持現狀即可，除非 bot 實際遇到多段程式碼 | 2026-12-12 |
| E-D4 | D4 | 事後補記（來源 0342d1a 當時「建議」欄）：刪（需 `git branch -D`，屬刪除未合併工作） | 2026-12-12 |
| E-D5 | D5 | 事後補記（來源 0342d1a 當時「建議」欄）：封存不合併：它是階段 1 的試驗 | 2026-12-12 |
| E-D6 | D6 | 事後補記（來源 0342d1a 當時「建議」欄）：等有新的真實任務時順便驗，不單獨花 | 2026-12-12 |
| E-D7 | D7 | 事後補記（來源 a2a44f2 當時「建議」欄）：見下方「inbox_hold 分流建議」 | 2026-12-12 |
| E-D8 | D8 | 事後補記（來源 1346830 當時「建議」欄）：桌面 app 開著時推播會被壓下；離開電腦時再測一次 | 2026-12-12 |
| E-D9 | D9 | 事後補記（來源 0342d1a 當時「建議」欄）：維持現狀：第一次 cancel 保留後悔空間；README 已寫明 | 2026-12-12 |
| E-D10 | D10 | 事後補記（來源 1346830 當時「建議」欄）：人做 | 2026-12-12 |
| E-D11 | D11 | 事後補記（來源 9ca7d57 當時「建議」欄）：核准：只是跑指定測試、唯讀；白名單本身不改 | 2026-12-12 |
| E-D12 | D12 | 事後補記（來源 015d4e1 當時「建議」欄）：方案 A：程式碼 PolyForm Noncommercial 1.0.0＋文件 CC BY-NC-SA 4.0（可展示、禁商用、須署名）；要公開前再決定即可 | 2026-12-12 |
| E-D13 | D13 | 當時未記 | 2026-12-12 |
| E-D14 | D14 | 事後補記（來源 056036a 當時「建議」欄）：tests.yml：在 GitHub 網頁直接改那一行，或交給雲端 session；skill：在 claude.ai 的 skill 設定修改 | 2026-12-12 |
| E-D15 | D15 | 當時未記 | 2026-12-12 |
| E-D16 | D16 | 當時未記 | 2026-12-12 |
| E-D17 | D17 | 當時未記 | 2026-12-12 |
| E-D18 | D18 | 當時未記 | 2026-12-12 |
| E-D19 | D19 | 當時未記 | 2026-12-12 |
| E-D20 | D20 | 當時未記 | 2026-12-12 |
| E-D21 | D21 | 當時未記 | 2026-12-12 |
| E-D22 | D22 | 決定當下記下（取自設計稿推薦理由，David 未另述）：task_events 從此不能被改刪、且可撤回（不產生不可逆資料）；日後若要回填 facts，只要 trigger 未被暫停或拔除，內容和現在相同；預期欄可由事實帳自動判定預期是否早於結果 | 2026-12-12 |
| E-D23 | D23 | 決定當下記下（取自設計稿推薦理由，David 未另述）：每天 1 輪就夠觀察一週的五項指標與額度消耗，再決定要不要加到 2 輪 | 2026-12-13 |
| E-D24 | D24 | 決定當下記下（取自設計稿推薦理由，David 未另述）：上傳後每個 session 都能叫用 PM 技能，和 frontier-proposal-tw 同方式 | 2026-12-13 |
| E-D25 | D25 | 決定當下記下（取自設計稿推薦理由，David 未另述）：先觀察一次實際缺口，恢復後的晨報第一行能讓 David 知道停過多久 | 2026-12-13 |

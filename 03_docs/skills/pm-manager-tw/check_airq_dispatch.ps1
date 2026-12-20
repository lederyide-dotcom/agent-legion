# PM 每日一輪用：唯讀檢查 airq-moenv-dispatch（每 20 分鐘觸發 GitHub moenv-data.yml）是否正常。
# 只讀紀錄檔與工作排程狀態，不碰 token 檔、不改排程。PowerShell 5.1 相容。
# 輸出第一行為摘要；結束碼：0 正常、1 需要寫進晨報（有 FAIL、紀錄過舊、缺檔或排程不在）。
[CmdletBinding()]
param(
    [string]$LogFile = (Join-Path $env:USERPROFILE '.airq\moenv-dispatch.log'),
    [string]$TaskName = 'airq-moenv-dispatch',
    [int]$WindowHours = 24,
    [int]$StaleMinutes = 60
)

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
$info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue
$state = if ($task) { [string]$task.State } else { '不存在' }

if (-not (Test-Path $LogFile)) {
    "ALERT 找不到紀錄檔 $LogFile；排程狀態=$state"
    exit 1
}

$now = [datetimeoffset]::Now
$since = $now.AddHours(-$WindowHours)
$ok = 0; $fail = 0; $bad = 0; $last = $null; $fails = @()

foreach ($line in (Get-Content -Path $LogFile -Encoding UTF8)) {
    $p = $line -split ' ', 3
    $t = [datetimeoffset]::MinValue
    if ($p.Count -lt 2 -or -not [datetimeoffset]::TryParse($p[0], [ref]$t)) { $bad++; continue }
    if ($null -eq $last -or $t -gt $last) { $last = $t }
    if ($t -lt $since) { continue }
    if ($p[1] -eq 'OK') { $ok++ }
    elseif ($p[1] -eq 'FAIL') { $fail++; $fails += $line }
    else { $bad++ }
}

$age = if ($null -ne $last) { [int][math]::Floor(($now - $last).TotalMinutes) } else { -1 }
$problems = @()
if ($fail -gt 0) { $problems += "近 $WindowHours 小時 FAIL $fail 次" }
if ($age -lt 0) { $problems += '紀錄檔沒有可解析的紀錄' }
elseif ($age -gt $StaleMinutes) { $problems += "最後紀錄已 $age 分鐘（超過 $StaleMinutes）" }
if (-not $task) { $problems += '工作排程不存在' }
elseif ($state -eq 'Disabled') { $problems += '工作排程已停用' }

$summary = "OK=$ok FAIL=$fail 無法解析=$bad 最後紀錄距今=${age}分 排程狀態=$state 上次結果=$($info.LastTaskResult) 下次=$($info.NextRunTime)"
if ($problems.Count -gt 0) {
    "ALERT $($problems -join '；') | $summary"
    $fails | Select-Object -Last 3
    exit 1
}
"OK $summary"
exit 0

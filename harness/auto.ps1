# Chạy một task harness bằng Claude Code không người (claude -p) với API key, có trần tiền.
#   powershell -File harness/auto.ps1 -Phase N1 [-Id T-N1-06] [-TaskBudget 15] [-TotalBudget 70] [-Model claude-opus-5-5] [-ExtraPrompt harness/auto-extra.md]
# Không -Id: lấy task đầu tiên "mở được" của run.ps1 next.
# Key: biến môi trường ANTHROPIC_API_KEY (của phiên hoặc của user). Không có key thì dừng (không dùng gói đăng nhập),
# trừ khi thêm -AllowLogin.
# Người thi hành chỉ làm việc và commit; script này kiểm approvals, post, rồi tích hợp (harness/tools/fin.sh).
# Log và sổ chi tiêu ở harness/logs/auto/ (không vào git).
param(
    [string]$Id = "",
    [double]$TaskBudget = 15,
    [double]$TotalBudget = 70,
    [string]$Model = "claude-opus-5-5",
    [string]$Phase = "",
    [string]$ExtraPrompt = "",
    [string]$CoAuthor = "Claude Opus 5.5 <noreply@anthropic.com>",
    [switch]$AllowLogin
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$logDir = Join-Path $root "harness\logs\auto"
New-Item -ItemType Directory -Force $logDir | Out-Null
$ledger = Join-Path $logDir "spend.json"

function Say($m) { Write-Host "[auto] $m" }
function Harness { & powershell -NoProfile -File (Join-Path $root "harness\run.ps1") @args | Out-Host; return $LASTEXITCODE }

# 1. Key và trần tiền.
$key = $env:ANTHROPIC_API_KEY
if (-not $key) { $key = [Environment]::GetEnvironmentVariable("ANTHROPIC_API_KEY", "User") }
if (-not $key -and -not $AllowLogin) { Say "chưa có ANTHROPIC_API_KEY; dừng (thêm -AllowLogin để chạy bằng gói đăng nhập)"; exit 2 }
$spent = 0.0
$runs = @()
if (Test-Path $ledger) {
    $parsed = Get-Content $ledger -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($r in $parsed) { $runs += $r; $spent += [double]$r.cost }
}
if ($spent + $TaskBudget -gt $TotalBudget) { Say ("đã tiêu {0:N2}$; thêm một task (trần {1}$) sẽ vượt trần tổng {2}$. Dừng." -f $spent, $TaskBudget, $TotalBudget); exit 2 }

# 2. Cây sạch, chọn task.
if (git status --porcelain) { Say "cây git chưa sạch; commit hay dọn trước"; git status --short; exit 2 }
if (-not $Id) {
    if (-not $Phase) { Say "cần -Phase hoặc -Id"; exit 2 }
    $line = (& powershell -NoProfile -File harness\run.ps1 next --phase $Phase --max 1 --dry) | Where-Object { $_ -match "mở được: (T-[A-Z0-9]+-[A-Z0-9]+)" } | Select-Object -First 1
    if (-not $line) { Say "không còn task mở được ở phase $Phase"; exit 0 }
    $Id = [regex]::Match($line, "T-[A-Z0-9]+-[A-Z0-9]+").Value
}
$taskLog = Join-Path $root "harness\logs\$Id"
New-Item -ItemType Directory -Force $taskLog | Out-Null
$base = (git rev-parse HEAD).Trim()
Say ("task $Id, base $base, đã tiêu {0:N2}$ / {1}$" -f $spent, $TotalBudget)

if ((Harness start $Id) -ne 0) { Say "run.ps1 start $Id lỗi"; exit 1 }
# start ghi state.json: commit để người thi hành bắt đầu từ cây sạch.
if (git status --porcelain) { git commit -q -m "harness: start $Id`n`nCo-Authored-By: $CoAuthor" -- harness/state.json harness/STATUS.md | Out-Null }
$base = (git rev-parse HEAD).Trim()

# 3. Lời dặn: lời dặn của harness cộng phần chạy không người.
$promptFile = Join-Path $taskLog "auto-prompt.md"
$taskPrompt = (& powershell -NoProfile -File harness\run.ps1 prompt $Id) -join "`n"
$extra = @"

## Chạy không người (auto.ps1)

- Không ai trả lời câu hỏi. Gặp chỗ mơ hồ thì chọn cách hợp lý nhất, làm tiếp, ghi rõ vào mục "Lệch so với task" của file kết quả.
- Đọc `CLAUDE.md` ở gốc repo trước (nếu có): luật cấm, cách commit, công cụ chạy test.
- Chạy cả bộ test của project một lần ở cuối, ghi số đạt/đỏ vào mục Kiểm tra.
- Chỉ `run.ps1 post $Id --dry`; không post thật, không `integrate`, không `fin.sh`: script gọi bạn sẽ làm.
- Xong thì commit mọi file của task trong một commit tiêu đề `${Id}: <mô tả>` (trailer theo CLAUDE.md). Không push.
- Câu trả lời cuối cùng: 3 đến 6 dòng tiếng Việt, gồm đã làm gì, test bao nhiêu đạt, chỗ nào chưa chắc.
"@
if ($ExtraPrompt -and (Test-Path $ExtraPrompt)) { $extra += "`n" + (Get-Content $ExtraPrompt -Raw -Encoding UTF8) }
[IO.File]::WriteAllText($promptFile, $taskPrompt + $extra, $utf8)

# 4. Môi trường sạch cho claude con: bỏ mọi biến CLAUDE*/ANTHROPIC* của app đang chạy (proxy, phiên cha).
$saved = @{}
@(Get-ChildItem Env:) | Where-Object { $_.Name -match '^(CLAUDE|ANTHROPIC_)' } | ForEach-Object { $saved[$_.Name] = $_.Value; Remove-Item "Env:$($_.Name)" -ErrorAction SilentlyContinue }
if ($key) { $env:ANTHROPIC_API_KEY = $key }

$allowed = @("Bash", "PowerShell", "Read", "Edit", "Write", "Glob", "Grep", "TodoWrite", "WebSearch", "WebFetch")
$denied = @("Bash(git push:*)", "Bash(git push)", "Bash(ssh:*)", "Bash(scp:*)", "PowerShell(git push:*)",
            "Edit(harness/approvals/**)", "Write(harness/approvals/**)", "Edit(harness/thresholds.json)", "Write(harness/thresholds.json)")
$stream = Join-Path $taskLog "auto.jsonl"
if (Test-Path $stream) { Remove-Item $stream }
$ask = "Làm đúng một task theo lời dặn trong file harness/logs/$Id/auto-prompt.md (đọc hết file trước khi làm)."
Say "chạy claude -p ($Model, trần task $TaskBudget$), log: $stream"
$started = Get-Date
try {
    & claude -p $ask --model $Model --output-format stream-json --verbose --max-budget-usd $TaskBudget `
        --permission-mode acceptEdits --allowedTools $allowed --disallowedTools $denied --no-session-persistence |
        ForEach-Object { [IO.File]::AppendAllText($stream, $_ + "`n", $utf8) }
} finally {
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
    foreach ($k in $saved.Keys) { Set-Item "Env:$k" $saved[$k] }
}

# 5. Chi phí và kết luận của người thi hành.
$result = Get-Content $stream -Encoding UTF8 | Where-Object { $_ -match '"type":"result"' } | Select-Object -Last 1 | ConvertFrom-Json
$cost = if ($result -and $result.total_cost_usd) { [double]$result.total_cost_usd } else { 0.0 }
$minutes = [math]::Round(((Get-Date) - $started).TotalMinutes, 1)
$runs += [pscustomobject]@{ id = $Id; at = $started.ToString("s"); cost = $cost; minutes = $minutes; model = $Model; subtype = $result.subtype; turns = $result.num_turns }
[IO.File]::WriteAllText($ledger, ($runs | ConvertTo-Json -Depth 4), $utf8)
Say ("xong lượt claude: {0:N2}$, {1} phút, {2} lượt, kết thúc '{3}'; tổng đã tiêu {4:N2}$" -f $cost, $minutes, $result.num_turns, $result.subtype, ($spent + $cost))
if ($result.result) { Say "báo cáo của người thi hành:"; Write-Host $result.result }

# 6. Rào chắn: không ai được đụng approvals hay ngưỡng.
$touched = @(git diff --name-only $base HEAD -- harness/approvals harness/thresholds.json) + @(git status --porcelain -- harness/approvals harness/thresholds.json)
if ($touched | Where-Object { $_ }) { Say "CẢNH BÁO: approvals hoặc thresholds bị đụng; không tích hợp. $($touched -join ', ')"; exit 1 }

# 7. Post thật rồi tích hợp.
$post = Harness post $Id
if ($post -eq 0 -or $post -eq 3) {
    $env:HARNESS_COAUTHOR = $CoAuthor
    & bash harness/tools/fin.sh $Id "chốt sau post"
    Say ("{0} đã tích hợp{1}" -f $Id, $(if ($post -eq 3) { ", còn chờ người duyệt" } else { "" }))
    exit 0
}
Say "post $Id đỏ (mã $post); không tích hợp. Xem harness/logs/$Id/"
exit 1

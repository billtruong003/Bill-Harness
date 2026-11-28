# Chạy liên tục các task mở được của một phase bằng harness/auto.ps1, mỗi lần một task, theo thứ tự phụ thuộc
# của run.ps1 next. Sau mỗi task đếm tiền còn lại; còn dưới MinLeft thì dừng. Mỗi task bị giới hạn để không bao giờ
# tiêu lấn xuống dưới MinLeft. Dừng khi: hết task mở được, task đỏ, còn dưới MinLeft, hay chỉ còn cổng (người duyệt).
#   powershell -File harness/autoloop.ps1 -Phase N1 -StartBalance 76.9 [-MinLeft 4] [-TaskCap 20]
# Báo cáo: harness/logs/auto/REPORT.md (viết lại sau mỗi task).
param(
    [Parameter(Mandatory = $true)][double]$StartBalance,
    [double]$MinLeft = 4,
    [double]$TaskCap = 20,
    [Parameter(Mandatory = $true)][string]$Phase,
    [string]$Model = "claude-opus-5-5"
)
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $utf8
$logDir = Join-Path $root "harness\logs\auto"
New-Item -ItemType Directory -Force $logDir | Out-Null
$ledger = Join-Path $logDir "spend.json"
$report = Join-Path $logDir "REPORT.md"
$began = Get-Date
$lines = New-Object System.Collections.Generic.List[string]

function Spent {
    if (-not (Test-Path $ledger)) { return 0.0 }
    $s = 0.0
    $parsed = Get-Content $ledger -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($r in $parsed) { $s += [double]$r.cost }
    return $s
}
function Write-Report($why) {
    $left = $StartBalance - (Spent)
    $body = @("# Chạy tự động phase $Phase", "",
        ("Bắt đầu {0:yyyy-MM-dd HH:mm}, cập nhật {1:yyyy-MM-dd HH:mm}. Số dư lúc đầu {2:N2}$, còn khoảng **{3:N2}$** (đếm từ sổ chi tiêu, không phải số dư thật trên Console)." -f $began, (Get-Date), $StartBalance, $left),
        "", "**Trạng thái:** $why", "", "| Task | Kết quả | Chi phí | Phút | Còn lại |", "|---|---|---|---|---|") + $lines
    [IO.File]::WriteAllText($report, ($body -join "`n") + "`n", $utf8)
}

$done = @{}
while ($true) {
    $left = $StartBalance - (Spent)
    $budget = [math]::Min($TaskCap, $left - $MinLeft)
    if ($budget -lt 2) { Write-Report ("dừng: còn {0:N2}$, dưới mức {1}$ cộng một task tối thiểu" -f $left, $MinLeft); break }

    $open = (& powershell -NoProfile -File harness\run.ps1 next --phase $Phase --max 1 --dry) |
        Where-Object { $_ -match "mở được: (T-[A-Z0-9]+-[A-Z0-9]+)" } |
        ForEach-Object { [regex]::Match($_, "T-[A-Z0-9]+-[A-Z0-9]+").Value } |
        Where-Object { $_ -notmatch "-GATE$" -and -not $done.ContainsKey($_) }
    $id = @($open)[0]
    if (-not $id) { Write-Report "dừng: hết task mở được ở phase $Phase (còn lại là cổng cần người duyệt, hoặc task chờ phụ thuộc)"; break }

    Write-Host ("[loop] {0}: trần {1:N2}$, còn {2:N2}$" -f $id, $budget, $left)
    $t0 = Get-Date
    & powershell -NoProfile -File harness\auto.ps1 -Id $id -TaskBudget $budget -TotalBudget ($StartBalance - $MinLeft) -Model $Model -Phase $Phase
    $code = $LASTEXITCODE
    $done[$id] = $true
    $cost = (Spent) - ($StartBalance - $left)
    $after = $StartBalance - (Spent)
    $status = switch ($code) { 0 { "xanh, đã tích hợp" } 1 { "ĐỎ hoặc rào chắn, chưa tích hợp" } default { "không chạy (mã $code)" } }
    $lines.Add(("| {0} | {1} | {2:N2}$ | {3:N0} | {4:N2}$ |" -f $id, $status, $cost, ((Get-Date) - $t0).TotalMinutes, $after))
    if ($code -ne 0) { Write-Report "dừng: $id $status. Log ở harness/logs/$id/ (auto.jsonl, DIAGNOSIS.md nếu có)."; break }
    Write-Report "đang chạy"
}
Write-Host "[loop] xong; báo cáo: $report"
Get-Content $report -Encoding UTF8 | Write-Host

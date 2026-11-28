# Máy trạng thái của harness. Logic ở lib/machine.py; file này chỉ chọn python và chuyển tham số.
#   run.ps1 validate | missing [--scope N2] | status [--phase N2] | next [--phase N2] [--max 1] [--dry]
#   run.ps1 start <ID> | post <ID> [--dry] | integrate <ID> | adopt <ID> --commit <sha> --reason "..."
#   run.ps1 mark <ID> not-applicable --reason "..." | reopen <ID> --reason "..."
#   run.ps1 audit [--phase N2] | gate <PHASE> | report | prompt <ID> | baseline | sync [--dry] [--force]
#   run.ps1 bootstrap [--stage env|server|device] | server start|status|publish (chỉ adapter SpacetimeDB)
# Thử trên bản chép state: $env:HARNESS_STATE = "<thư mục tạm>\state.json" trước khi gọi.
# Trên macOS/Linux dùng run.sh với cùng tham số.
$python = (Get-Command python).Source
& $python (Join-Path $PSScriptRoot "lib\machine.py") @args
exit $LASTEXITCODE

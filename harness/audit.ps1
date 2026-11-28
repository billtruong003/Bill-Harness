# Sau mỗi nhóm: chạy lại check của mọi task đã tích hợp, báo hồi quy.
& (Join-Path $PSScriptRoot "run.ps1") audit @args
exit $LASTEXITCODE

# Kiểm môi trường theo giai đoạn: -Stage env | server | device. Đỏ thì thoát 1 kèm cách sửa. Không tự sửa.
param([ValidateSet("env", "server", "device")][string]$Stage = "env")
& (Join-Path $PSScriptRoot "run.ps1") bootstrap --stage $Stage
exit $LASTEXITCODE

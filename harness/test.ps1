# Test của chính harness (không cần Unity hay server). Chạy trước khi tin vào harness.
$python = (Get-Command python).Source
& $python -m unittest discover -s (Join-Path $PSScriptRoot "tests") -t $PSScriptRoot -v
exit $LASTEXITCODE

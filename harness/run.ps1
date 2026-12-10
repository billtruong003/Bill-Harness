# Bill Harness CLI wrapper (Windows). Logic lives in lib/cli.py.
$python = (Get-Command python).Source
& $python (Join-Path $PSScriptRoot "lib\cli.py") @args
exit $LASTEXITCODE

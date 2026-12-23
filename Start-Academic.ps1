param([string]$Config=(Join-Path $PSScriptRoot 'private-config.json'))
$ErrorActionPreference='Stop'
$configPath=(Resolve-Path -LiteralPath $Config).Path
$settings=Get-Content -LiteralPath $configPath -Raw|ConvertFrom-Json
$worker=Get-Content -LiteralPath $settings.worker_config -Raw|ConvertFrom-Json
$env:PYTHONDONTWRITEBYTECODE='1'
$log=Join-Path $PSScriptRoot 'academic-server.log'
& $worker.python (Join-Path $PSScriptRoot 'bridge\serve.py') --config $configPath *>> $log
exit $LASTEXITCODE

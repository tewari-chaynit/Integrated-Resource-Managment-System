param([string]$Destination = "backups")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$name = "irms-{0}.dump" -f (Get-Date -Format "yyyyMMdd-HHmmss")
$path = Join-Path (Resolve-Path -LiteralPath $Destination).Path $name
$container = docker compose ps -q db
if (-not $container) { throw "Database container is not running." }
docker compose exec -T db pg_dump -U irms -d irms -Fc -f /tmp/irms-backup.dump
if ($LASTEXITCODE -ne 0) { throw "Database backup failed." }
docker cp "${container}:/tmp/irms-backup.dump" $path
if ($LASTEXITCODE -ne 0) { throw "Copying backup failed." }
Write-Output $path

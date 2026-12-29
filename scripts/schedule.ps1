param([string]$Time = "10:00")
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$exe = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "Run uv sync first" }
if (-not (Test-Path -LiteralPath (Join-Path $root '.env.backup'))) { throw "Configure .env.backup first" }
$name = 'ServiceCenterDailyBackup'
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw "Task already exists. Edit it in Task Scheduler." }
$when = [datetime]::ParseExact($Time, 'HH:mm', [cultureinfo]::InvariantCulture)
$action = New-ScheduledTaskAction -Execute $exe -Argument '-m scripts.backup' -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $when
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal
Get-ScheduledTaskInfo -TaskName $name | Select-Object NextRunTime, LastTaskResult

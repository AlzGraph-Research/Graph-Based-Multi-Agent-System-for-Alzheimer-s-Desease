# Windows: run the node agent at log-on, in your session (so it can read input idle time).
# Edit the three values, then run in PowerShell:  .\install-windows.ps1
$Python = "$env:USERPROFILE\.venvs\alzgraph\Scripts\pythonw.exe"
$Env = @{ CLUSTER_ORCHESTRATOR = "http://alzgraph-cloud:8700";
          CLUSTER_TOKEN = "PASTE-THE-CLUSTER-TOKEN";
          CLUSTER_SLEEP = "23:30-07:00" }
foreach ($k in $Env.Keys) { [Environment]::SetEnvironmentVariable($k, $Env[$k], "User") }
$Action = New-ScheduledTaskAction -Execute $Python -Argument "-m alzgraph.cluster node"
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet -Priority 7 -RestartCount 99 `
  -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "AlzGraph node agent" -Action $Action -Trigger $Trigger `
  -Settings $Settings -Force
Start-ScheduledTask -TaskName "AlzGraph node agent"

<#
  LAN-237: let the cockpit web account (aionweb) START the scheduled task AI-OM-assist, and nothing else.
  The cockpit's "run now" button asks the sign-in service (aionweb) to run  schtasks.exe /run /tn AI-OM-assist .
  Task Scheduler checks that right on the task's own security descriptor, so this script adds one allow entry to
  the descriptor of  \AI-OM-assist  only: (A;;GRGX;;;<aionweb SID>)  = read + execute. No change right, no delete
  right, no other task, no folder or file permission, no password, no group membership.
  Uses the Schedule.Service COM object that ships with Windows (no module, no download).
  Idempotent: any entry aionweb already has on that task is dropped and the one above is added; the descriptor is
  written back only when its text changed. Other entries are left as they are.
  Registering the task again (register_aiom_tasks.ps1) replaces the descriptor, so that script calls this one after
  AI-OM-assist is registered; setup_aion_web.ps1 calls it too. Without aionweb or without the task it does nothing.
  -Remove : take the entry away again (rollback). The old descriptor text is printed first, for the record.
  Usage (elevated, on aiom): powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\assist_run_acl.ps1 [-Remove]
#>
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$taskName = 'AI-OM-assist'   # task \AI-OM-assist in the root folder; no other task is ever read or changed
$userName = 'aionweb'
$account = Get-LocalUser -Name $userName -ErrorAction SilentlyContinue
if (-not $account) { "assist run right: $userName does not exist yet, nothing to do"; return }
$sid = $account.SID.Value
$service = New-Object -ComObject 'Schedule.Service'
$service.Connect()
$task = $null
try { $task = $service.GetFolder('\').GetTask($taskName) } catch { $task = $null }
if (-not $task) { "assist run right: task \$taskName is not registered yet (register_aiom_tasks.ps1), nothing to do"; return }
$before = [string]$task.GetSecurityDescriptor(4)   # 4 = DACL only
# Drop every entry of aionweb: an entry is  (type;flags;rights;object;inherit-object;SID)  with no nesting.
$entry = '\([^;()]*;[^;()]*;[^;()]*;[^;()]*;[^;()]*;' + [regex]::Escape($sid) + '\)'
$kept = [regex]::Replace($before, $entry, '')
$after = $kept
if (-not $Remove) { $after = $kept + "(A;;GRGX;;;$sid)" }
if ($after -ceq $before) { "assist run right: unchanged ($taskName)"; return }
"assist run right: old descriptor of \$taskName : $before"
$task.SetSecurityDescriptor($after, 0)
$check = [string]$task.GetSecurityDescriptor(4)
if ($Remove) {
  if ($check -match [regex]::Escape($sid)) { throw "assist run right: $userName still has an entry on \$taskName" }
  "assist run right: removed ($taskName)"
} else {
  if ($check -notmatch [regex]::Escape("(A;;GRGX;;;$sid)")) { throw "assist run right: the entry for $userName was not stored on \$taskName" }
  "assist run right: granted read+execute to $userName on \$taskName only"
}

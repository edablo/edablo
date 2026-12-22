<# : edablo daily copy for Windows (T2436). Double-click to set it up.
@echo off
setlocal
set "EDABLO_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([ScriptBlock]::Create((Get-Content -Raw -LiteralPath $env:EDABLO_SELF)))"
pause
exit /b
#>
param([switch]$Fetch)
# Downloads the encrypted daily copy of a company from edablo, and the attachments this
# computer does not have yet. It can read those and nothing else; what it downloads opens
# only with the owner's key file, which this program never needs.
#
# The attachments come first and the copy last, so a copy in the folder is always complete.
$ErrorActionPreference = 'Stop'
$Server  = '__SERVER__'
$Company = '__COMPANY__'
$Token   = '__TOKEN__'
$Hour    = __HOUR__
$Keep    = 30                       # copies kept on this computer
$TaskName = "edablo copy $Company"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Open-Url([string]$Path, [long]$From = 0) {
  $r = [Net.WebRequest]::Create($Server + $Path)
  $r.Headers['Authorization'] = "Bearer $Token"
  $r.UserAgent = 'edablo-copy/1'
  $r.Timeout = 120000
  $r.ReadWriteTimeout = 120000
  $r.AllowAutoRedirect = $false     # the token goes to this server only
  if ($From -gt 0) { $r.AddRange($From) }
  $r.GetResponse()
}

function Get-Json([string]$Path) {
  $res = Open-Url $Path
  try {
    $reader = New-Object IO.StreamReader($res.GetResponseStream(), [Text.Encoding]::UTF8)
    $reader.ReadToEnd() | ConvertFrom-Json
  } finally { $res.Close() }
}

# Download into <target>.part, go on from where it broke, rename when whole.
function Save-Url([string]$Path, [string]$Target, [long]$Size = 0, [string]$Sha256 = '') {
  $part = "$Target.part"
  $have = 0
  if ($Size -gt 0 -and (Test-Path -LiteralPath $part)) { $have = (Get-Item -LiteralPath $part).Length }
  if ($have -gt $Size) { Remove-Item -LiteralPath $part; $have = 0 }
  if ($Size -eq 0 -or $have -lt $Size) {
    $res = Open-Url $Path $have
    try {
      if ([int]$res.StatusCode -notin 200, 206) { throw "The server answered $([int]$res.StatusCode)." }
      $mode = [IO.FileMode]::Create
      if ($have -gt 0 -and [int]$res.StatusCode -eq 206) { $mode = [IO.FileMode]::Append } else { $have = 0 }
      $expected = $res.ContentLength
      $out = New-Object IO.FileStream($part, $mode)
      try { $res.GetResponseStream().CopyTo($out, 1048576) } finally { $out.Close() }
    } finally { $res.Close() }
    $got = (Get-Item -LiteralPath $part).Length - $have
    if ($expected -ge 0 -and $got -ne $expected) { throw 'The connection broke; the next run goes on from here.' }
  }
  if ($Sha256 -and (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ne $Sha256) {
    Remove-Item -LiteralPath $part
    throw 'The downloaded copy is damaged; the next run downloads it again.'
  }
  Move-Item -LiteralPath $part -Destination $Target -Force
}

function Write-Log([string]$Text) {
  $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $Text
  Write-Host $line
  Add-Content -LiteralPath (Join-Path $Folder 'log.txt') -Value $line -Encoding UTF8
}

function Get-Copy {
  New-Item -ItemType Directory -Force -Path $Folder | Out-Null
  $lock = $null
  try { $lock = [IO.File]::Open((Join-Path $Folder 'running.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
  catch { Write-Host 'It is already downloading.'; return $true }
  try {
    $copy = (Get-Json '/api/copies/ready').copy
    if (-not $copy) { Write-Host 'No daily copy on the server yet.'; return $true }
    # Names come from the server: nothing but a plain file name may become a path.
    if ($copy.name -notmatch '^edablo-[A-Za-z0-9_-]+\.zip\.age$' -or $copy.key -notmatch '^[a-z0-9]{8}$') { throw 'Unexpected answer from the server.' }
    $target = Join-Path $Folder $copy.name
    if (Test-Path -LiteralPath $target) { Write-Host 'The newest copy is already on this computer.'; return $true }

    # A folder per key: after a change of the key every attachment is downloaded again.
    $files = Join-Path $Folder ('files-' + $copy.key)
    New-Item -ItemType Directory -Force -Path $files | Out-Null
    $new = 0
    $missing = 0
    foreach ($name in @((Get-Json "/api/copies/$($copy.id)/attachments").names)) {
      if ($name -notmatch '^[A-Za-z0-9_-][A-Za-z0-9._-]*$') { $missing++; continue }
      $file = Join-Path $files "$name.age"
      if (Test-Path -LiteralPath $file) { continue }
      try { Save-Url "/api/copies/$($copy.id)/attachments/$([Uri]::EscapeDataString($name))" $file; $new++ }
      catch {
        $e = $_.Exception
        while ($e -and -not ($e -is [Net.WebException])) { $e = $e.InnerException }
        if ($e -and $e.Response -and [int]$e.Response.StatusCode -eq 404) { $missing++ } else { throw }
      }
    }
    Save-Url "/api/copies/$($copy.id)/file" $target $copy.size $copy.sha256
    Write-Log "Downloaded $($copy.name), new attachments: $new, not available: $missing"
    Get-ChildItem -LiteralPath $Folder -Filter 'edablo-*.zip.age' | Where-Object { $_.Name -like '*.age' } |
      Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item
    Get-ChildItem -LiteralPath $Folder -Filter 'edablo-*.zip.age.part' | Remove-Item
    return $true
  } catch {
    Write-Log "Not downloaded: $($_.Exception.Message)"
    return $false
  } finally { $lock.Close() }
}

if ($Fetch) {
  $Folder = (Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'folder.txt')).Trim()
  if (Get-Copy) { exit 0 } else { exit 1 }
}

# ---- set up ---------------------------------------------------------------------------
$App = Join-Path $env:LOCALAPPDATA "edablo-copy\$Company"
$Installed = Join-Path $App 'edablo-copy.ps1'
$FolderFile = Join-Path $App 'folder.txt'
$Folder = Join-Path ([Environment]::GetFolderPath('MyDocuments')) "edablo copies\$Company"
if (Test-Path -LiteralPath $FolderFile) { $Folder = (Get-Content -Raw -Encoding UTF8 -LiteralPath $FolderFile).Trim() }

Write-Host ''
Write-Host "  Daily copy of `"$Company`" from edablo to this computer"
Write-Host ''
if (Test-Path -LiteralPath $Installed) {
  if ((Read-Host '  Already set up. Enter = set up again, R = remove it') -eq 'R') {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $App -Recurse
    Write-Host "  Removed. The copies stay in $Folder"
    return
  }
}
$answer = (Read-Host "  Folder for the copies (Enter = $Folder)").Trim().Trim('"')
if ($answer) { $Folder = $answer }
if (-not [IO.Path]::IsPathRooted($Folder)) { Write-Host '  Type the whole path, for example D:\edablo'; return }
New-Item -ItemType Directory -Force -Path $Folder, $App | Out-Null
Copy-Item -LiteralPath $env:EDABLO_SELF -Destination $Installed -Force
Unblock-File -LiteralPath $Installed
Set-Content -LiteralPath $FolderFile -Value $Folder -Encoding UTF8

# Every 3 hours, first half an hour after the copy is made. A computer that was off
# fetches the copy when it is on again.
$run = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Installed`" -Fetch"
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $run
$trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date.AddHours($Hour).AddMinutes(30)) -RepetitionInterval (New-TimeSpan -Hours 3)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 24)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host ''
Write-Host "  Ready. Copies will come to $Folder"
Write-Host '  Downloading the newest one now. The first time it may take long...'
Get-Copy | Out-Null
Write-Host ''
Write-Host '  You can close this window and delete the downloaded set-up file.'

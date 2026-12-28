# Install/uninstall smoke test for the Gyrus installer, on this PC's real HKCU.
#   powershell -ExecutionPolicy Bypass -File packaging\smoke_install.ps1 [-Installer dist\Gyrus-Setup-x.y.z.exe]
#   powershell -ExecutionPolicy Bypass -File packaging\smoke_install.ps1 -SelfTest   # its cleanup code, on a throwaway key
#
# Rules (it runs on shared state, so it never "restores" anything generically):
# - It refuses to run next to a real Gyrus (install, registry key, shortcuts, a running app).
# - Before installing it takes its own `reg export` of HKCU App Paths, Classes\Directory and Environment; after the
#   run it exports them again and requires the files to be byte-identical (otherwise: stop and report, nothing reverted).
# - The `codemander` command was dropped in Codemander v1.0.2. Setup and the uninstaller run `--integration command off` to
#   clean up v1.0.0/1.0.1 installs; the smoke plants that old state (bin\gyrus.exe + the App Paths key) and checks
#   it is gone after an upgrade and after the uninstall.
# - Cleanup removes only what Gyrus owns, by exact name: the two Directory shell\Gyrus keys,
#   App Paths\gyrus.exe, HKCU\Software\Gyrus, our uninstall key, and our exact bin entry in the user PATH
#   (only that entry, value type kept). Parent keys of those go only if they didn't exist before and are now empty.
# - Everything else is only checked: any other difference against the before-snapshot is reported as FAIL, never
#   reverted. A reg export of the touched trees is taken first (its folder is printed at the start).
# - The app it launches runs with APPDATA, LOCALAPPDATA, USERPROFILE and HOME in a temp folder; it stops only the
#   processes it started (by PID). Setup and the uninstaller each get 120 s, then only that PID tree is killed.

param([string]$Installer, [switch]$SelfTest)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
$AppId = '{AD7AFB3F-7196-4BAE-8249-A9568510FD12}'   # packaging\gyrus.iss
$Hkcu = [Microsoft.Win32.Registry]::CurrentUser
$UninstallSub = "Software\Microsoft\Windows\CurrentVersion\Uninstall\${AppId}_is1"
$StartMenuLnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Gyrus.lnk'
$DesktopLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Gyrus.lnk'
$RealInstall = Join-Path $env:LOCALAPPDATA 'Programs\Gyrus'
$TimeoutMs = 120000
$EnvKey = 'Environment'
# What Gyrus owns, by exact name (the only keys cleanup may delete).
$OwnedKeys = @('Software\Classes\Directory\shell\Gyrus', 'Software\Classes\Directory\Background\shell\Gyrus',
               'Software\Microsoft\Windows\CurrentVersion\App Paths\gyrus.exe', 'Software\Gyrus', $UninstallSub)
# The trees that are checked (snapshot before, compare after; never written).
$Watched = @('Software\Classes\Directory\shell', 'Software\Classes\Directory\Background\shell',
             'Software\Microsoft\Windows\CurrentVersion\App Paths', 'Software\Gyrus', $UninstallSub)

# Exported before and after, compared byte for byte (the broad trees, not just what Gyrus owns).
$ExportTrees = @('Software\Microsoft\Windows\CurrentVersion\App Paths', 'Software\Classes\Directory', 'Environment')

$Failures = New-Object System.Collections.Generic.List[string]
function Fail([string]$Why) { $script:Failures.Add($Why); Write-Host "FAIL: $Why" -ForegroundColor Red }
function Pass([string]$What) { Write-Host "ok:   $What" }

# ---- reading the registry (structured records; nothing is parsed back out of strings) -------------------------
function Get-PathValue {
    $k = $Hkcu.OpenSubKey($EnvKey)
    try {
        if ($null -eq $k -or -not ($k.GetValueNames() -contains 'Path')) { return $null }
        return [pscustomobject]@{
            Value = [string]$k.GetValue('Path', $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            Kind  = [string]$k.GetValueKind('Path') }
    } finally { if ($k) { $k.Close() } }
}

function Get-Records([string]$Sub) {
    # One record per key and per value under HKCU\$Sub, each serialized with ConvertTo-Json (compared as whole
    # strings, never split). Binary data is base64, multi-strings stay arrays.
    $out = New-Object System.Collections.Generic.List[string]
    $todo = New-Object System.Collections.Generic.Stack[string]
    $todo.Push($Sub)
    while ($todo.Count -gt 0) {
        $path = $todo.Pop()
        $k = $Hkcu.OpenSubKey($path)
        if ($null -eq $k) { continue }
        try {
            $out.Add((ConvertTo-Json -Compress ([ordered]@{ key = $path })))
            foreach ($n in $k.GetValueNames()) {
                $kind = [string]$k.GetValueKind($n)
                $v = $k.GetValue($n, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                if ($v -is [byte[]]) { $v = [Convert]::ToBase64String($v) }
                $out.Add((ConvertTo-Json -Compress -Depth 3 ([ordered]@{ key = $path; name = $n; kind = $kind; data = $v })))
            }
            foreach ($c in $k.GetSubKeyNames()) { $todo.Push("$path\$c") }
        } finally { $k.Close() }
    }
    [string[]]$arr = $out.ToArray()
    [Array]::Sort($arr, [StringComparer]::Ordinal)
    return , $arr
}

function Get-Ancestors([string]$Key) {
    $parts = $Key.Split('\')
    $list = @()
    for ($n = $parts.Length - 1; $n -ge 1; $n--) { $list += ($parts[0..($n - 1)] -join '\') }   # deepest first
    return $list
}

function Get-Snapshot {
    $trees = @{}
    foreach ($w in $Watched) { [string[]]$r = Get-Records $w; $trees[$w] = $r }
    $parents = @{}
    foreach ($o in $OwnedKeys) { foreach ($a in (Get-Ancestors $o)) { $parents[$a] = $null -ne $Hkcu.OpenSubKey($a) } }
    return [pscustomobject]@{ Path = Get-PathValue; Trees = $trees; Parents = $parents }
}

function Compare-Snapshot($Before) {
    # Report only: every difference against the snapshot, as readable lines.
    $diffs = New-Object System.Collections.Generic.List[string]
    $now = Get-PathValue
    if (($null -eq $Before.Path) -ne ($null -eq $now)) { $diffs.Add('PATH value appeared or disappeared') }
    elseif ($null -ne $now -and ($now.Value -cne $Before.Path.Value -or $now.Kind -ne $Before.Path.Kind)) {
        $diffs.Add("PATH differs: was [$($Before.Path.Kind)] '$($Before.Path.Value)', now [$($now.Kind)] '$($now.Value)'")
    }
    foreach ($w in $Watched) {
        $was = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
        $is = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
        foreach ($r in @($Before.Trees[$w])) { if ($r) { [void]$was.Add($r) } }
        [string[]]$cur = Get-Records $w
        foreach ($r in $cur) { if ($r) { [void]$is.Add($r) } }
        foreach ($r in $was) { if (-not $is.Contains($r)) { $diffs.Add("gone:  $r") } }
        foreach ($r in $is) { if (-not $was.Contains($r)) { $diffs.Add("added: $r") } }
    }
    return , $diffs
}

# ---- cleanup: only what Gyrus owns, idempotent ------------------------------------------------------------
function Remove-Owned($Before, [string]$OurEntry) {
    # Returns what it had to remove (empty when the uninstaller already did its job).
    $removed = New-Object System.Collections.Generic.List[string]
    foreach ($o in $OwnedKeys) {
        if ($Hkcu.OpenSubKey($o)) { $Hkcu.DeleteSubKeyTree($o, $false); $removed.Add("HKCU\$o") }
    }
    $ancestors = @($OwnedKeys | ForEach-Object { Get-Ancestors $_ } | Sort-Object -Unique |
                   Sort-Object -Property { $_.Split('\').Length } -Descending)
    foreach ($a in $ancestors) {
        if ($Before.Parents.ContainsKey($a) -and -not $Before.Parents[$a]) {   # we know it didn't exist before
            $k = $Hkcu.OpenSubKey($a)
            if ($k) {
                $empty = $k.SubKeyCount -eq 0 -and $k.ValueCount -eq 0
                $k.Close()
                if ($empty) { $Hkcu.DeleteSubKey($a, $false); $removed.Add("HKCU\$a (empty parent we created)") }
            }
        }
    }
    $now = Get-PathValue
    $unchanged = ($null -eq $now -and $null -eq $Before.Path) -or
                 ($null -ne $now -and $null -ne $Before.Path -and $now.Value -ceq $Before.Path.Value -and $now.Kind -eq $Before.Path.Kind)
    if (-not $unchanged -and $null -ne $now -and $OurEntry) {
        $parts = $now.Value.Split(';')   # splitting our own PATH value on its separator; only exact copies of our entry go
        $kept = @($parts | Where-Object { $_ -cne $OurEntry })
        if ($kept.Count -ne $parts.Count) {
            $k = $Hkcu.OpenSubKey($EnvKey, $true)
            try {
                $joined = $kept -join ';'
                if ($joined -eq '' -and $null -eq $Before.Path) { $k.DeleteValue('Path') }   # it didn't exist before
                else { $k.SetValue('Path', $joined, [Microsoft.Win32.RegistryValueKind]$now.Kind) }
            } finally { $k.Close() }
            $removed.Add("PATH entry $OurEntry")
        }
    }
    return , $removed
}

# ---- processes ------------------------------------------------------------------------------------------------
function Test-Mutex {
    $m = $null
    if ([System.Threading.Mutex]::TryOpenExisting('GyrusAppMutex', [ref]$m)) { $m.Dispose(); return $true }
    return $false
}

function Wait-Until([scriptblock]$Cond, [int]$Seconds) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) { if (& $Cond) { return $true }; Start-Sleep -Milliseconds 250 }
    return [bool](& $Cond)
}

function Stop-Ours($Proc) {
    if ($Proc -and -not $Proc.HasExited) { & taskkill.exe /PID $Proc.Id /T /F 2>&1 | Out-Null; [void]$Proc.WaitForExit(15000) }
}

function Invoke-Bounded([string]$File, [string[]]$Arguments, [string]$What) {
    # Start, wait up to 120 s, kill only that PID tree on timeout. Returns the exit code, or $null on timeout.
    $script:Running = Start-Process -FilePath $File -ArgumentList $Arguments -PassThru
    try {
        if (-not $script:Running.WaitForExit($TimeoutMs)) { Fail "$What did not finish in $($TimeoutMs / 1000) s: killed PID $($script:Running.Id)"; Stop-Ours $script:Running; return $null }
        return $script:Running.ExitCode
    } finally { Stop-Ours $script:Running; $script:Running = $null }
}

function Assert-NoCommand([string]$When) {
    # The command is gone: no bin folder, no App Paths\gyrus.exe, no bin entry in the user PATH.
    $p = Get-PathValue
    $bad = @()
    if (Test-Path $Bin) { $bad += 'bin folder' }
    if ($Hkcu.OpenSubKey($OwnedKeys[2])) { $bad += 'App Paths\gyrus.exe' }
    if ($p -and ($p.Value.Split(';') -ccontains $Bin)) { $bad += 'PATH entry' }
    if ($bad) { Fail "command leftovers ${When}: $($bad -join ', ')" } else { Pass "no command leftovers $When (no bin, App Paths, PATH entry)" }
}

function Get-RegString([string]$Sub, [string]$Name) {
    $k = $Hkcu.OpenSubKey($Sub)
    if ($null -eq $k) { return $null }
    try { return $k.GetValue($Name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) } finally { $k.Close() }
}

# ---- -SelfTest: the cleanup and compare code on a throwaway key; the real PATH and keys are never touched ------
if ($SelfTest) {
    $t = 'Software\GyrusSmokeSelfTest'
    if ($Hkcu.OpenSubKey($t)) { throw "HKCU\$t already exists" }
    $EnvKey = "$t\Env"
    $OwnedKeys = @("$t\Shell\Gyrus", "$t\New\Deep\Gyrus")
    $Watched = @("$t\Shell", "$t\Other")
    try {
        $k = $Hkcu.CreateSubKey($EnvKey); $k.SetValue('Path', 'C:\a;%TEMP%\b;', 'ExpandString'); $k.Close()
        $k = $Hkcu.CreateSubKey("$t\Shell\Keep"); $k.SetValue('', 'x'); $k.SetValue('bin', [byte[]]@(1, 2, 255), 'Binary')
        $k.SetValue('multi', [string[]]@('p', 'q|r'), 'MultiString'); $k.Close()
        $Hkcu.CreateSubKey("$t\Other").Close()
        $snap = Get-Snapshot
        if ($snap.Parents["$t\New"] -or -not $snap.Parents["$t\Shell"]) { throw 'self-test: parent snapshot is wrong' }
        # what an install would add ...
        $k = $Hkcu.CreateSubKey("$t\Shell\Gyrus\command"); $k.SetValue('', 'cmd'); $k.Close()
        $Hkcu.CreateSubKey("$t\New\Deep\Gyrus").Close()
        $k = $Hkcu.OpenSubKey($EnvKey, $true); $k.SetValue('Path', 'C:\a;%TEMP%\b;;C:\ours\bin', 'ExpandString'); $k.Close()
        # ... and a change by someone else, which must be reported and left alone
        $k = $Hkcu.OpenSubKey("$t\Other", $true); $k.SetValue('foreign', 'keep me'); $k.Close()
        $removed = Remove-Owned $snap 'C:\ours\bin'
        $again = Remove-Owned $snap 'C:\ours\bin'
        $diffs = Compare-Snapshot $snap
        $p = Get-PathValue
        $problems = @()
        if ($removed.Count -ne 5) { $problems += "removed $($removed.Count) things: $($removed -join '; ')" }
        if ($again.Count -ne 0) { $problems += 'second cleanup was not a no-op' }
        if ($p.Value -cne 'C:\a;%TEMP%\b;' -or $p.Kind -ne 'ExpandString') { $problems += "PATH now [$($p.Kind)] '$($p.Value)'" }
        if ($Hkcu.OpenSubKey("$t\New")) { $problems += 'empty new parent left' }
        if (-not $Hkcu.OpenSubKey("$t\Shell\Keep")) { $problems += 'a key that was there is gone' }
        if ((Get-RegString "$t\Other" 'foreign') -ne 'keep me') { $problems += 'the foreign change was reverted' }
        if ($diffs.Count -ne 1 -or $diffs[0] -notlike 'added:*foreign*') { $problems += "compare: $($diffs -join ' / ')" }
        if ($problems) { $problems | ForEach-Object { Write-Host "SELF-TEST: $_" -ForegroundColor Red }; exit 1 }
        Write-Host "SELF-TEST PASSED (removed: $($removed -join '; '); the foreign change was reported, not reverted)" -ForegroundColor Green
    } finally { $Hkcu.DeleteSubKeyTree($t, $false) }
    exit 0
}

# ---- refuse to run next to a real install ----------------------------------------------------------------------
if (-not $Installer) {
    $ver = (& (Join-Path $Root '.venv\Scripts\python.exe') -c "import gyrus; print(gyrus.__version__)").Trim()
    $Installer = Join-Path $Root "dist\Gyrus-Setup-$ver.exe"
}
if (-not (Test-Path $Installer)) { throw "No installer at $Installer (run packaging\build.ps1)" }
$refuse = @()
foreach ($o in $OwnedKeys) { if ($Hkcu.OpenSubKey($o)) { $refuse += "HKCU\$o" } }
if (Test-Path $RealInstall) { $refuse += "an install folder ($RealInstall)" }
if (Test-Path $StartMenuLnk) { $refuse += "a Start menu shortcut ($StartMenuLnk)" }
if (Test-Path $DesktopLnk) { $refuse += "a desktop shortcut ($DesktopLnk)" }
if (Test-Mutex) { $refuse += 'a running Gyrus (GyrusAppMutex)' }
if ($refuse) { Write-Host "Refusing to run: this PC has $($refuse -join '; ')." -ForegroundColor Red; exit 2 }

# ---- backup and snapshot (before anything is installed) --------------------------------------------------------
$Backup = Join-Path ([IO.Path]::GetTempPath()) ("gyrus-smoke-backup-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force $Backup | Out-Null
Write-Host "Registry backup (reg export) in: $Backup"
$i = 0
foreach ($w in @($EnvKey) + $Watched) {
    $i++
    if (-not $Hkcu.OpenSubKey($w)) { continue }
    $file = Join-Path $Backup ("{0}-{1}.reg" -f $i, ($w -replace '[\\{}]', '_'))
    & reg.exe export "HKCU\$w" $file /y 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $file)) { Write-Host "reg export of HKCU\$w failed: not installing." -ForegroundColor Red; exit 3 }
}
$Exports = Join-Path $Backup 'bytes-before'
New-Item -ItemType Directory -Force $Exports | Out-Null
function Export-Trees([string]$Folder) {
    $j = 0
    foreach ($w in $ExportTrees) {
        $j++
        $file = Join-Path $Folder ("{0}.reg" -f $j)
        & reg.exe export "HKCU\$w" $file /y 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $file)) { return $false }
    }
    return $true
}
if (-not (Export-Trees $Exports)) { Write-Host 'reg export of App Paths / Classes\Directory / Environment failed: not installing.' -ForegroundColor Red; exit 3 }
$before = Get-Snapshot
$before | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 (Join-Path $Backup 'snapshot.json')

$Temp = Join-Path ([IO.Path]::GetTempPath()) ("gyrus-smoke-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$Dir = Join-Path $Temp 'app'
$Bin = Join-Path $Dir 'bin'
$Home_ = Join-Path $Temp 'home'
New-Item -ItemType Directory -Force $Home_, (Join-Path $Home_ 'AppData\Roaming'), (Join-Path $Home_ 'AppData\Local') | Out-Null
Write-Host "Installer: $Installer"
Write-Host "Install folder: $Dir"
Write-Host "PATH before: [$(if ($before.Path) { $before.Path.Kind } else { 'absent' })] $(if ($before.Path) { $before.Path.Value.Length } else { 0 }) chars"
$installStarted = $false
$uninstalled = $false
$app = $null
$Running = $null

function Invoke-Uninstall([string]$Why) {
    # Idempotent: runs only if the uninstaller is still there and hasn't completed.
    $unins = Join-Path $Dir 'unins000.exe'
    if ($script:uninstalled -or -not (Test-Path $unins)) { return }
    $t = Get-Date
    $code = Invoke-Bounded $unins @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART') "the uninstaller ($Why)"
    if ($null -ne $code -and $code -ne 0) { Fail "uninstaller exited with $code" }
    # The uninstaller hands off to a temp copy of itself and returns: wait for the work to finish.
    if (Wait-Until { -not (Test-Path $Dir) -and -not $Hkcu.OpenSubKey($UninstallSub) } 120) {
        $script:uninstalled = $true
        Pass ("silent uninstall ($Why), {0:N1} s" -f ((Get-Date) - $t).TotalSeconds)
    } else { Fail "uninstall ($Why) did not finish within 120 s" }
}

try {
    # ---- install -------------------------------------------------------------------------------------------------
    $t = Get-Date
    $installStarted = $true   # before the start: from here on, cleanup always runs
    $code = Invoke-Bounded $Installer @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER',
                                        "/DIR=`"$Dir`"", '/TASKS=contextmenu') 'Setup'
    if ($code -ne 0) { throw "Setup exited with '$code'" }
    Pass ("silent install, exit 0, {0:N1} s" -f ((Get-Date) - $t).TotalSeconds)

    foreach ($f in 'Gyrus.exe', 'gyrus-hook.exe', 'gyrus-launch.exe',
                   'LICENSE.txt', 'THIRD-PARTY-NOTICES.txt', 'unins000.exe') {
        if (Test-Path (Join-Path $Dir $f)) { Pass "installed $f" } else { Fail "missing $f" }
    }
    if (Test-Path (Join-Path $Dir 'gyrus-stub.exe')) { Fail 'gyrus-stub.exe is still shipped' } else { Pass 'no gyrus-stub.exe (command dropped)' }
    Assert-NoCommand 'after install'
    # An old v1.0.0/1.0.1 install with the command on: its bin folder and App Paths key (Gyrus-owned names).
    New-Item -ItemType Directory -Force $Bin | Out-Null
    Set-Content -Path (Join-Path $Bin 'codemander.exe') -Value 'old stub'
    $k = $Hkcu.CreateSubKey($OwnedKeys[2]); $k.SetValue('', (Join-Path $Bin 'codemander.exe')); $k.Close()
    Pass 'planted an old command-on state (bin\gyrus.exe + App Paths key)' 
    $vi = (Get-Item (Join-Path $Dir 'Gyrus.exe')).VersionInfo
    if ($vi.CompanyName -eq 'skealeye' -and $vi.ProductName -eq 'Gyrus') { Pass "version resource: $($vi.CompanyName) / $($vi.ProductName) $($vi.FileVersion)" }
    else { Fail "version resource: '$($vi.CompanyName)' '$($vi.ProductName)'" }
    if (Test-Path $StartMenuLnk) { Pass 'Start menu shortcut' } else { Fail "no Start menu shortcut at $StartMenuLnk" }
    if (Test-Path $DesktopLnk) { Fail 'desktop shortcut made without its task' } else { Pass 'no desktop shortcut (task not chosen)' }

    $launchCmd = "`"$(Join-Path $Dir 'gyrus-launch.exe')`" `"%V`""
    foreach ($k in $OwnedKeys[0..1]) {
        $label = Get-RegString $k ''; $cmd = Get-RegString "$k\command" ''; $icon = Get-RegString $k 'Icon'
        if ($label -eq 'Open in Gyrus' -and $cmd -eq $launchCmd -and $icon -eq "$(Join-Path $Dir 'Gyrus.exe'),0") { Pass "HKCU\$k" }
        else { Fail "HKCU\$k : label '$label', command '$cmd', icon '$icon'" }
    }
    $pathNow = Get-PathValue
    if ($pathNow -and $before.Path -and $pathNow.Kind -ne $before.Path.Kind) { Fail "PATH type changed to $($pathNow.Kind)" }
    if ($Hkcu.OpenSubKey($UninstallSub)) { Pass 'Apps list entry (HKCU uninstall key)' } else { Fail 'no HKCU uninstall key' }
    $dispIcon = Get-RegString $UninstallSub 'DisplayIcon'
    if ($dispIcon -like "*Gyrus.exe*") { Pass "DisplayIcon $dispIcon" } else { Fail "DisplayIcon '$dispIcon'" }

    # ---- upgrade over it: the boxes start from what is on now, and an unticked box turns its integration off -----
    $upgrade = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', "/DIR=`"$Dir`"")
    $code = Invoke-Bounded $Installer $upgrade 'Setup (upgrade, no task list)'
    if ($code -ne 0) { throw "Setup (upgrade, no task list) exited with '$code'" }
    $menuOn = { (Get-RegString "$($OwnedKeys[0])\command" '') -eq $launchCmd -and (Get-RegString "$($OwnedKeys[1])\command" '') -eq $launchCmd }
    if (& $menuOn) { Pass 'upgrade with no task list kept the right-click entry on' } else { Fail 'upgrade with no task list changed the right-click entry' }
    Assert-NoCommand 'after the upgrade over a command-on install'
    if (Test-Path $DesktopLnk) { Fail 'upgrade made a desktop shortcut' }
    $code = Invoke-Bounded $Installer ($upgrade + '/MERGETASKS=!contextmenu') 'Setup (upgrade, right-click unticked)'
    if ($code -ne 0) { throw "Setup (upgrade, right-click unticked) exited with '$code'" }
    if (-not (Get-RegString $OwnedKeys[0] '') -and -not (Get-RegString $OwnedKeys[1] '')) { Pass 'upgrade with the right-click box unticked turned it off' }
    else { Fail 'upgrade with the right-click box unticked left it on' }
    $code = Invoke-Bounded $Installer $upgrade 'Setup (upgrade again, no task list)'
    if ($code -ne 0) { throw "Setup (upgrade again) exited with '$code'" }
    if (-not (Get-RegString $OwnedKeys[0] '')) { Pass 'the next upgrade kept the right-click entry off' }
    else { Fail 'the next upgrade turned the right-click entry back on' }
    Assert-NoCommand 'after the last upgrade'

    # ---- launch, check, close (our own process tree only) -------------------------------------------------------
    $saved = @{ APPDATA = $env:APPDATA; LOCALAPPDATA = $env:LOCALAPPDATA; USERPROFILE = $env:USERPROFILE; HOME = $env:HOME }
    try {
        $env:APPDATA = Join-Path $Home_ 'AppData\Roaming'; $env:LOCALAPPDATA = Join-Path $Home_ 'AppData\Local'
        $env:USERPROFILE = $Home_; $env:HOME = $Home_
        $t = Get-Date
        $app = Start-Process -FilePath (Join-Path $Dir 'Gyrus.exe') -WorkingDirectory $Home_ -PassThru
    } finally { foreach ($n in @($saved.Keys)) { [Environment]::SetEnvironmentVariable($n, $saved[$n], 'Process') } }
    if (Wait-Until { Test-Mutex } 30) { Pass ("app started (PID $($app.Id)), GyrusAppMutex held after {0:N1} s" -f ((Get-Date) - $t).TotalSeconds) }
    else { Fail 'the app did not create GyrusAppMutex within 30 s' }
    if (Wait-Until { $app.Refresh(); $app.MainWindowHandle -ne [IntPtr]::Zero } 30) { Pass "window: '$($app.MainWindowTitle)'" }
    else { Fail 'no app window within 30 s' }
    if (Test-Path (Join-Path $Home_ 'AppData\Roaming\Gyrus\instance.json')) { Pass 'data went to the temp APPDATA' }
    else { Fail 'no instance.json in the temp APPDATA' }
    Stop-Ours $app
    if ($app.HasExited) { Pass "closed PID $($app.Id) and its children" } else { Fail "PID $($app.Id) still running" }
    if (Wait-Until { -not (Test-Mutex) } 10) { Pass 'mutex released' } else { Fail 'mutex still held' }

    # ---- uninstall -----------------------------------------------------------------------------------------------
    Invoke-Uninstall 'the test'
    if (Test-Path $Dir) { Fail "install folder left: $(@(Get-ChildItem $Dir -Recurse -Name) -join ', ')" } else { Pass 'install folder gone' }
    if (Test-Path $StartMenuLnk) { Fail 'Start menu shortcut left' } else { Pass 'Start menu shortcut gone' }
    if (Test-Path (Join-Path $Home_ 'AppData\Roaming\Gyrus')) { Pass 'silent uninstall kept the (temp) data' }
    Assert-NoCommand 'after uninstall' 
}
catch {
    Fail "$($_.Exception.Message)"
}
finally {
    # Runs on errors and on Ctrl+C too. Every step is safe to repeat.
    Stop-Ours $Running
    Stop-Ours $app
    if ($installStarted) {
        Invoke-Uninstall 'cleanup'
        $removed = Remove-Owned $before $Bin
        foreach ($r in $removed) { Fail "left behind and removed by cleanup: $r" }
        if (Test-Path $StartMenuLnk) {
            $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($StartMenuLnk).TargetPath
            if ($lnk -like "$Dir\*") { Remove-Item $StartMenuLnk -Force; Fail 'Start menu shortcut left (removed)' }
        }
    }
    $After = Join-Path $Backup 'bytes-after'
    New-Item -ItemType Directory -Force $After | Out-Null
    if (-not (Export-Trees $After)) { Fail 'the after-run reg export failed' }
    else {
        foreach ($n in 1..$ExportTrees.Count) {
            $a = Join-Path $Exports "$n.reg"; $b = Join-Path $After "$n.reg"
            if ((Get-FileHash $a -Algorithm SHA256).Hash -eq (Get-FileHash $b -Algorithm SHA256).Hash) { Pass "reg export of HKCU\$($ExportTrees[$n - 1]) is byte-identical to before" }
            else { Fail "reg export of HKCU\$($ExportTrees[$n - 1]) differs from before (STOP and report; nothing was reverted)" }
        }
    }
    $diffs = Compare-Snapshot $before
    if ($diffs.Count -eq 0) { Pass 'registry and PATH are exactly as before (PATH byte-identical, same type)' }
    else { foreach ($d in $diffs) { Fail "differs from the snapshot (reported, not changed): $d" } }
    if (Test-Path $Temp) { Remove-Item $Temp -Recurse -Force -ErrorAction SilentlyContinue }
    if ($Failures.Count -gt 0) { Write-Host "Registry backup kept in $Backup (reg import <file> restores a tree)." -ForegroundColor Yellow }
}

if ($Failures.Count -gt 0) { Write-Host "SMOKE FAILED ($($Failures.Count) problems)" -ForegroundColor Red; exit 1 }
Remove-Item $Backup -Recurse -Force -ErrorAction SilentlyContinue
Write-Host 'SMOKE PASSED' -ForegroundColor Green
exit 0

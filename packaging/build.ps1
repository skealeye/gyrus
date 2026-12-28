# Build Gyrus: the one-folder bundle dist\Gyrus\ (Gyrus.exe, gyrus-hook.exe, gyrus-launch.exe),
# then the installer dist\Gyrus-Setup-<version>.exe (Inno Setup 6) and dist\SHA256SUMS.
# Run from a normal PowerShell:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Needs the repo .venv (pip install -e .[dev]), Node/npm and Inno Setup 6. Stops at the first error.
# -Publish: also create the GitHub release v<version> (installer + SHA256SUMS) that the in-app update check reads.
# Needs gh signed in, a clean, pushed HEAD and no tag or release v<version> yet; all checked before the build starts.

param([switch]$Publish)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Web = Join-Path $Root 'web'
$Dist = Join-Path $Root 'dist'
$Work = Join-Path $Root 'build\pyinstaller'
$Out = Join-Path $Dist 'Gyrus'
$BuildMd = Join-Path $PSScriptRoot 'BUILD.md'
$VersionDir = Join-Path $Root 'build\version'

# The ffmpeg bundled for screen recording: a pinned BtbN LGPL build (no GPL parts). BtbN autobuilds expire after a
# while; when the download 404s, pick a current win64-lgpl zip at
# https://github.com/BtbN/FFmpeg-Builds/releases, re-pin both values and update FFMPEG_VERSION in notices.py.
$FfmpegUrl = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-16-15-29/ffmpeg-n9.0.2-57-gd838f9f9ae-win64-lgpl-9.0.zip'
$FfmpegSha256 = 'c0499a84b984b695b85e03fa9e92c1449721ee4d185da727cbba91406ddb0e3f'
$FfmpegDir = Join-Path $Root 'build\ffmpeg'
# The build is --enable-version3, so its LICENSE.txt is the LGPLv3, which supplements the GPLv3: ship that text too
# (the zip has no copy). The FFmpeg tag matches the pinned build's n9.0.2.
$FfmpegGplUrl = 'https://raw.githubusercontent.com/FFmpeg/FFmpeg/n9.0.2/COPYING.GPLv3'
$FfmpegGplSha256 = '8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903'

function Invoke-Step([string]$What, [scriptblock]$Command) {
    Write-Host "==> $What"
    # PyInstaller and npm log to stderr; under 'Stop' Windows PowerShell would treat that as a failure. The exit
    # code is what counts.
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    & $Command
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code -ne 0) { throw "$What failed (exit code $code)" }
}

if (-not (Test-Path $Python)) { throw "No .venv python at $Python. Create it and run: .venv\Scripts\python -m pip install -e .[dev]" }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm was not found on PATH (Node.js is needed to build the web UI).' }
$Iscc = @((Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
          (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
          (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw 'Inno Setup 6 (ISCC.exe) was not found. Install it from https://jrsoftware.org/isdl.php' }

# The version lives in gyrus/__init__.py; everything else (exe resources, installer) is stamped from it.
$appVer = (& $Python -c "import gyrus; print(gyrus.__version__)").Trim()
if ($appVer -notmatch '^\d+\.\d+\.\d+$') { throw "Unexpected version '$appVer' in gyrus/__init__.py" }
$verTuple = (($appVer.Split('.') + '0') -join ', ')
$copyright = 'Copyright (c) 2026 skealeye. All rights reserved.'

function Invoke-Native([scriptblock]$Command) {
    # Runs a native command for its exit code and output, without stderr counting as a PowerShell error.
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $out = @(& $Command 2>&1 | ForEach-Object { "$_" })
    return @{ Code = $LASTEXITCODE; Out = ($out -join "`n").TrimEnd() }
}

function Get-TrackedChanges {
    $r = Invoke-Native { git -C $Root status --porcelain --untracked-files=no }
    if ($r.Code -ne 0) { throw "git status failed: $($r.Out)" }
    return @($r.Out -split "`n" | Where-Object { $_ } | ForEach-Object { $_.Substring(3).Trim('"') })
}

function Test-PublishReady {
    # Everything -Publish needs, checked before the (long) build so it fails fast. Returns what the publish step uses.
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw '-Publish: the GitHub CLI (gh) was not found on PATH. Install it from https://cli.github.com' }
    $r = Invoke-Native { gh auth status --hostname github.com }
    if ($r.Code -ne 0) { throw "-Publish: gh is not signed in to github.com. Run: gh auth login`n$($r.Out)" }
    # The repository is the one the update check reads (gyrus/updates.py RELEASES_URL), so they cannot drift apart.
    $url = (& $Python -c "from gyrus.updates import RELEASES_URL; print(RELEASES_URL)").Trim()
    if ($url -notmatch '^https://api\.github\.com/repos/([^/]+/[^/]+)/releases/latest$') { throw "-Publish: unexpected RELEASES_URL '$url' in gyrus/updates.py" }
    $repo = $Matches[1]
    $dirty = @(Get-TrackedChanges)
    if ($dirty.Count) { throw "-Publish: commit or revert the changes to tracked files first (the release is tagged at HEAD):`n  $($dirty -join "`n  ")" }
    $head = (& git -C $Root rev-parse HEAD).Trim()
    $r = Invoke-Native { git -C $Root fetch --quiet --tags origin }
    if ($r.Code -ne 0) { throw "-Publish: git fetch origin failed: $($r.Out)" }
    $r = Invoke-Native { git -C $Root branch -r --contains $head }
    if ($r.Code -ne 0 -or -not $r.Out) { throw "-Publish: HEAD $head is not on origin yet. Push it first (the release tag is created on GitHub at this commit)." }
    $tag = "v$appVer"
    $r = Invoke-Native { git -C $Root rev-parse -q --verify "refs/tags/$tag" }
    if ($r.Code -eq 0) { throw "-Publish: the tag $tag already exists. Bump the version (gyrus/__init__.py and the other version files) for a new release." }
    $r = Invoke-Native { git -C $Root ls-remote --exit-code --tags origin "refs/tags/$tag" }
    if ($r.Code -eq 0) { throw "-Publish: the tag $tag already exists on origin. Bump the version for a new release." }
    if ($r.Code -ne 2) { throw "-Publish: could not list origin's tags: $($r.Out)" }
    $r = Invoke-Native { gh release view $tag --repo $repo --json tagName }
    if ($r.Code -eq 0) { throw "-Publish: the release $tag already exists in $repo. Bump the version for a new release." }
    $r = Invoke-Native { gh release list --repo $repo --exclude-drafts --exclude-pre-releases --limit 1 --json tagName --jq '.[0].tagName // empty' }
    if ($r.Code -ne 0) { throw "-Publish: gh release list failed for ${repo}: $($r.Out)" }
    $prev = $r.Out
    # The update check offers a release only when its tag is newer than the installed version (gyrus/updates.py is_newer).
    if ($prev -and $prev -match '^v(\d+(\.\d+){1,3})$' -and [version]$Matches[1] -ge [version]$appVer) {
        throw "-Publish: $tag is not newer than the latest release $prev, so installed copies would never offer it."
    }
    $r = Invoke-Native { gh repo view $repo --json visibility --jq .visibility }
    if ($r.Code -eq 0 -and $r.Out -ne 'PUBLIC') {
        Write-Warning "$repo is $($r.Out): GitHub answers the update check with 404 until the repository is public."
    }
    Write-Host "==> -Publish checks passed: will release $tag of $repo at $head (previous release: $(if ($prev) { $prev } else { 'none' }))"
    return @{ Repo = $repo; Tag = $tag; Head = $head; Prev = $prev }
}

function Publish-Release($Ready, [string]$Setup, [string]$Sums, [string]$Hash) {
    # The release the update check reads: tag v<version>, not a draft or prerelease, marked latest, with exactly the
    # assets Gyrus-Setup-<version>.exe and SHA256SUMS ("<sha256>  <file name>").
    $head = (& git -C $Root rev-parse HEAD).Trim()
    if ($head -ne $Ready.Head) { throw "-Publish: HEAD moved during the build ($($Ready.Head) -> $head). Nothing was published; run the build again." }
    # The build itself rewrites these two tracked files; anything else changed means the build is not HEAD.
    $dirty = @(Get-TrackedChanges | Where-Object { $_ -notin @('packaging/BUILD.md', 'packaging/THIRD-PARTY-NOTICES.txt') })
    if ($dirty.Count) { throw "-Publish: tracked files changed during the build, so the installer may not match HEAD. Nothing was published:`n  $($dirty -join "`n  ")" }
    $name = Split-Path -Leaf $Setup
    $line = "$Hash  $name"
    if ([IO.File]::ReadAllText($Sums).Trim() -ne $line) { throw "-Publish: $Sums does not hold '$line'" }
    if ((Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower() -ne $Hash) { throw "-Publish: $name changed after it was hashed" }

    $subjects = @()
    if ($Ready.Prev -and (Invoke-Native { git -C $Root rev-parse -q --verify "refs/tags/$($Ready.Prev)" }).Code -eq 0) {
        $r = Invoke-Native { git -C $Root log --no-merges --format=%s "$($Ready.Prev)..$head" }
        if ($r.Code -ne 0) { throw "-Publish: git log $($Ready.Prev)..HEAD failed: $($r.Out)" }
        # Build bookkeeping commits say nothing about the app.
        $subjects = @($r.Out -split "`n" | Where-Object { $_ -and $_ -notmatch 'record the [\d.]+ build in BUILD\.md$' -and $_ -notmatch '^docs: v[\d.]+ build tool versions$' })
    }
    $notesArgs = @('--generate-notes')
    if ($subjects.Count) {
        $notes = @(
            "## Gyrus $appVer", '',
            "What is new since $($Ready.Prev)",
            ($subjects | ForEach-Object { "- $_" }), '',
            'Install',
            "Download $name and run it. It installs for your user only (no admin). Installed copies offer this update",
            'themselves (Settings, Updates).', '',
            'Windows may show "Windows protected your PC" (SmartScreen), because the installer is not code-signed.',
            'Click "More info", then "Run anyway".', '',
            'Requires Windows 10 or 11 with the Microsoft Edge WebView2 runtime (already on Windows 11) and Claude Code.', '',
            "SHA-256: $line"
        ) | ForEach-Object { $_ }
        $notesFile = Join-Path $Root 'build\release-notes.md'
        Write-Utf8 $notesFile (($notes -join "`n") + "`n")
        $notesArgs = @('--notes-file', $notesFile)
    }
    Invoke-Step "Create the GitHub release $($Ready.Tag) in $($Ready.Repo)" {
        gh release create $Ready.Tag $Setup $Sums --repo $Ready.Repo --target $head --title "Gyrus $appVer" --latest @notesArgs
    }
    $r = Invoke-Native { gh release view $Ready.Tag --repo $Ready.Repo --json isDraft,isPrerelease,assets }
    if ($r.Code -ne 0) { throw "-Publish: created $($Ready.Tag) but could not read it back: $($r.Out)" }
    $rel = $r.Out | ConvertFrom-Json
    $assets = @($rel.assets | ForEach-Object { $_.name })
    if ($rel.isDraft -or $rel.isPrerelease -or $assets -cnotcontains $name -or $assets -cnotcontains 'SHA256SUMS') {
        throw "-Publish: $($Ready.Tag) is not what the update check needs (draft $($rel.isDraft), prerelease $($rel.isPrerelease), assets: $($assets -join ', ')). Fix it on GitHub."
    }
    Write-Host "==> Released $($Ready.Tag) ($name, SHA256SUMS), marked latest: https://github.com/$($Ready.Repo)/releases/tag/$($Ready.Tag)"
}

function Write-Utf8([string]$Path, [string]$Text) {
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding($false)))
}

function Write-VersionInfo([string]$Name, [string]$Description) {
    # PyInstaller's version-resource file (read by gyrus.spec).
    $text = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($verTuple), prodvers=($verTuple), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'skealeye'),
      StringStruct('FileDescription', '$Description'),
      StringStruct('FileVersion', '$appVer'),
      StringStruct('InternalName', '$Name'),
      StringStruct('LegalCopyright', '$copyright'),
      StringStruct('OriginalFilename', '$Name.exe'),
      StringStruct('ProductName', 'Gyrus'),
      StringStruct('ProductVersion', '$appVer')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
    Write-Utf8 (Join-Path $VersionDir "$Name.txt") $text
}

function Get-FfmpegGpl {
    $gpl = Join-Path $FfmpegDir 'COPYING.GPLv3'
    if ((Test-Path $gpl) -and ((Get-FileHash $gpl -Algorithm SHA256).Hash.ToLower() -eq $FfmpegGplSha256)) { return }
    Write-Host '==> Downloading COPYING.GPLv3 (FFmpeg n9.0.2)'
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $FfmpegGplUrl -OutFile $gpl -UseBasicParsing
    } catch {
        if (Test-Path $gpl) { Remove-Item $gpl -Force }
        throw "Could not download ${FfmpegGplUrl}: $($_.Exception.Message)"
    }
    $got = (Get-FileHash $gpl -Algorithm SHA256).Hash.ToLower()
    if ($got -ne $FfmpegGplSha256) { Remove-Item $gpl -Force; throw "COPYING.GPLv3 sha256 is $got, expected $FfmpegGplSha256." }
}

function Get-Ffmpeg {
    # build\ffmpeg\ffmpeg.exe and LICENSE.txt, from the pinned zip (kept in build\ffmpeg, hash-checked each build).
    $zip = Join-Path $FfmpegDir (Split-Path -Leaf $FfmpegUrl)
    $exe = Join-Path $FfmpegDir 'ffmpeg.exe'
    $lic = Join-Path $FfmpegDir 'LICENSE.txt'
    New-Item -ItemType Directory -Force $FfmpegDir | Out-Null
    $verified = (Test-Path $zip) -and ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -eq $FfmpegSha256)
    if (-not $verified) {
        if (Test-Path $zip) { Remove-Item $zip -Force }
        Write-Host "==> Downloading ffmpeg ($(Split-Path -Leaf $FfmpegUrl))"
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $FfmpegUrl -OutFile $zip -UseBasicParsing
        } catch {
            if (Test-Path $zip) { Remove-Item $zip -Force }
            throw "Could not download the pinned ffmpeg ($FfmpegUrl): $($_.Exception.Message). BtbN autobuilds expire: re-pin `$FfmpegUrl and `$FfmpegSha256 at the top of build.ps1 (and FFMPEG_VERSION in notices.py)."
        }
        $got = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
        if ($got -ne $FfmpegSha256) { Remove-Item $zip -Force; throw "ffmpeg zip sha256 is $got, expected $FfmpegSha256. Re-pin `$FfmpegUrl and `$FfmpegSha256 at the top of build.ps1." }
        $verified = $false
    }
    if (-not $verified -or -not (Test-Path $exe) -or -not (Test-Path $lic)) {
        Write-Host '==> Extracting ffmpeg.exe and LICENSE.txt'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $za = [IO.Compression.ZipFile]::OpenRead($zip)
        try {
            foreach ($want in @(@{ Suffix = '/bin/ffmpeg.exe'; To = $exe }, @{ Suffix = '/LICENSE.txt'; To = $lic })) {
                $entry = $za.Entries | Where-Object { $_.FullName.EndsWith($want.Suffix) } | Select-Object -First 1
                if (-not $entry) { throw "The ffmpeg zip has no $($want.Suffix)" }
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $want.To, $true)
            }
        } finally { $za.Dispose() }
    }
    Get-FfmpegGpl
}

Push-Location $Root
try {
    $ready = if ($Publish) { Test-PublishReady } else { $null }
    if (-not (Test-Path (Join-Path $Web 'node_modules'))) {
        Invoke-Step 'npm ci (web)' { npm --prefix $Web ci }
    }
    Invoke-Step 'Build the web UI (tsc + vite)' { npm --prefix $Web run build }
    Get-Ffmpeg
    Invoke-Step 'Check PyInstaller is installed' { & $Python -m PyInstaller --version }
    Write-Host '==> Version resources'
    New-Item -ItemType Directory -Force $VersionDir | Out-Null
    Write-VersionInfo 'Gyrus' 'Gyrus'
    Write-VersionInfo 'gyrus-hook' 'Gyrus hooks and status line'
    Write-VersionInfo 'gyrus-launch' 'Gyrus launcher'
    Invoke-Step 'PyInstaller' {
        & $Python -m PyInstaller (Join-Path $PSScriptRoot 'gyrus.spec') --noconfirm --clean --distpath $Dist --workpath $Work
    }

    $expected = @('Gyrus.exe', 'gyrus-hook.exe', 'gyrus-launch.exe',
                  '_internal\web\dist\index.html', '_internal\web\dist\fonts', '_internal\assets\icons\gyrus.ico',
                  '_internal\assets\splash\splash-360.bin',
                  '_internal\winpty\conpty.dll', '_internal\ffmpeg\ffmpeg.exe', '_internal\webview\lib\Microsoft.Web.WebView2.Core.dll')
    foreach ($rel in $expected) {
        if (-not (Test-Path (Join-Path $Out $rel))) { throw "The bundle is missing $rel" }
    }

    foreach ($exe in @('Gyrus.exe', 'gyrus-hook.exe', 'gyrus-launch.exe')) {
        $vi = (Get-Item (Join-Path $Out $exe)).VersionInfo
        if ($vi.CompanyName -ne 'skealeye' -or $vi.ProductName -ne 'Gyrus' -or -not "$($vi.FileVersion)".StartsWith($appVer)) {
            throw "$exe has no Gyrus version resource (company '$($vi.CompanyName)', version '$($vi.FileVersion)')"
        }
    }

    # The installer: license notices first (they ship in it), then Inno Setup.
    Invoke-Step 'Third-party notices' { & $Python (Join-Path $PSScriptRoot 'notices.py') }
    $Setup = Join-Path $Dist "Gyrus-Setup-$appVer.exe"
    if (Test-Path $Setup) { Remove-Item $Setup -Force }
    $isccLog = New-Object System.Collections.Generic.List[string]
    Invoke-Step 'Inno Setup (ISCC)' {
        & $Iscc "/DAppVersion=$appVer" "/DSourceDir=$Out" "/O$Dist" (Join-Path $PSScriptRoot 'gyrus.iss') 2>&1 |
            ForEach-Object { $isccLog.Add("$_"); if ("$_" -match 'Error|Warning|Compiler engine|Successful') { Write-Host "$_" } }
    }
    if (-not (Test-Path $Setup)) { throw "ISCC finished but $Setup is missing" }
    $innoVer = ($isccLog | Select-String -Pattern 'Compiler engine version:\s*(.+)$' | Select-Object -First 1)
    $innoVer = if ($innoVer) { $innoVer.Matches[0].Groups[1].Value.Trim() } else { 'Inno Setup 6 (version not reported)' }
    $hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower()
    Write-Utf8 (Join-Path $Dist 'SHA256SUMS') "$hash  $(Split-Path -Leaf $Setup)`n"
    $setupBytes = (Get-Item $Setup).Length
    $setupMb = [math]::Round($setupBytes / 1MB, 1)
    Write-Host "==> Installer: $Setup ($setupMb MB), sha256 $hash"

    # Record the tool versions this build was made with (between the markers in BUILD.md).
    $pyVer = (& $Python -c "import sys; print(sys.version.split()[0])").Trim()
    $piVer = (& $Python -m PyInstaller --version).Trim()
    $nodeVer = (& node --version).Trim()
    $npmVer = (& npm --version).Trim()
    $bytes = (Get-ChildItem $Out -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $sizeMb = [math]::Round($bytes / 1MB, 1)
    $block = @(
        '<!-- versions:start (written by build.ps1) -->',
        "- Gyrus: $appVer",
        "- Python: $pyVer",
        "- PyInstaller: $piVer",
        "- Node: $nodeVer, npm: $npmVer",
        "- Installer tool: $innoVer",
        "- Bundle size: $sizeMb MB ($bytes bytes)",
        "- Installer: Gyrus-Setup-$appVer.exe, $setupMb MB ($setupBytes bytes), sha256 $hash",
        "- Built: $(Get-Date -Format 'yyyy-MM-dd HH:mm')",
        '<!-- versions:end -->'
    ) -join "`n"
    $md = [IO.File]::ReadAllText($BuildMd)
    $pattern = '(?s)<!-- versions:start.*?<!-- versions:end -->'
    if ($md -notmatch $pattern) { throw "BUILD.md has no versions markers" }
    $md = [regex]::Replace($md, $pattern, { param($m) $block })
    [IO.File]::WriteAllText($BuildMd, $md, (New-Object Text.UTF8Encoding($false)))

    Write-Host "==> Done: $Out ($sizeMb MB), $Setup ($setupMb MB)"
    if ($Publish) {
        Publish-Release $ready $Setup (Join-Path $Dist 'SHA256SUMS') $hash
        Write-Host '==> Commit packaging\BUILD.md (and THIRD-PARTY-NOTICES.txt if it changed) as usual.'
    }
}
finally {
    Pop-Location
}

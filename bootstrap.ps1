param(
    [string]$homeDir = (Join-Path $env:APPDATA 'Pienify!'),
    [switch]$temp,
    [switch]$uninstall,
    [switch]$list,
    [switch]$noElevate,
    [switch]$fresh,
    [switch]$noTheme,
    [switch]$dryRun,
    [switch]$noUpdate,
    [switch]$yes,
    [string]$lang = '',
    [string]$updateUrl = 'https://pien-cat.github.io/version.json'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$pyVer = '3.14.11'
$pyUrl = "https://www.python.org/ftp/python/$pyVer/python-$pyVer-embed-amd64.zip"
$pySha = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
$wcVer = '2.4.2'
$wcUrl = 'https://files.pythonhosted.org/packages/6f/6a/1f8754de746474a049a841e139b443b250a96908d6913ccf2db9a4303584/windows_curses-2.4.2-cp314-cp314-win_amd64.whl'
$wcSha = '6c22cb0310500dfbfe54c76354e37070e300d5473596d48ac4f9c65b2d578b6f'
$rtTag = "python-$pyVer+windows-curses-$wcVer"
$appItems = 'pien.cmd', 'bootstrap.ps1', 'pien.py', 'VERSION', 'pienify', 'assets', 'translations', 'catalog'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
$wtWin = @('-w', 'new')
try {
    $cf = Join-Path $homeDir 'config.json'
    if (Test-Path $cf) {
        $c = Get-Content $cf -Raw | ConvertFrom-Json
        if ($c.maximized -or (($null -eq $c.maximized) -and $c.fullscreen)) { $wtWin += '-M' }
    }
} catch {}
if ($dryRun -and -not $fresh -and -not $env:WT_SESSION) {
    $wt = Get-Command wt.exe -ErrorAction SilentlyContinue
    if ($wt) {
        $a = $wtWin + @('--title', '"Pienify! (dry run)"', 'powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-homeDir', "`"$homeDir`"", '-dryRun', '-fresh', '-updateUrl', "`"$updateUrl`"")
        if ($noUpdate) { $a += '-noUpdate' }
        if ($noTheme) { $a += '-noTheme' }
        if ($temp) { $a += '-temp' }
        if ($lang) { $a += '-lang', $lang }
        Start-Process $wt.Source -ArgumentList $a
        exit
    }
}
if (-not $dryRun -and -not $noElevate -and -not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-homeDir', "`"$homeDir`"", '-fresh', '-updateUrl', "`"$updateUrl`"")
    if ($noTheme) { $a += '-noTheme' }
    if ($noUpdate) { $a += '-noUpdate' }
    if ($temp) { $a += '-temp' }
    if ($uninstall) { $a += '-uninstall' }
    if ($list) { $a += '-list' }
    if ($lang) { $a += '-lang', $lang }
    $wt = Get-Command wt.exe -ErrorAction SilentlyContinue
    if ($wt) {
        try {
            Start-Process $wt.Source -Verb RunAs -ArgumentList ($wtWin + @('--title', 'Pienify!', 'powershell.exe') + $a) -ErrorAction Stop
            exit
        } catch {}
    }
    Start-Process powershell.exe -Verb RunAs -ArgumentList $a
    exit
}

function say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c }
if ($lang) {
    $env:PIEN_LANG = $lang
    try {
        $cf = Join-Path $homeDir 'config.json'
        $cfg = if (Test-Path $cf) { Get-Content $cf -Raw | ConvertFrom-Json } else { New-Object PSObject }
        $cfg | Add-Member -NotePropertyName lang -NotePropertyValue $lang -Force
        New-Item -ItemType Directory -Force $homeDir | Out-Null
        [IO.File]::WriteAllText($cf, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
    } catch {}
}
$langs = @()
try {
    $code = $env:PIEN_LANG
    $cf = Join-Path $homeDir 'config.json'
    if (-not $code -and (Test-Path $cf)) { $code = (Get-Content $cf -Raw | ConvertFrom-Json).lang }
    foreach ($c in @($code, 'en')) {
        $f = Join-Path $PSScriptRoot "translations\$c.json"
        if ($c -and (Test-Path $f)) { $langs += , (Get-Content $f -Raw -Encoding UTF8 | ConvertFrom-Json) }
    }
} catch {}
function tr($k) {
    foreach ($l in $langs) { $v = $l.boot.$k; if ($null -ne $v) { return $v } }
    return $k
}

$esc = [char]27
function osc($s) { "$esc]$s$esc\" }
function theme {
    try {
        Add-Type -Namespace Pien -Name Con -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int h);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out int m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, int m);
'@
        $h = [Pien.Con]::GetStdHandle(-11)
        $m = 0
        if ([Pien.Con]::GetConsoleMode($h, [ref]$m)) { [void][Pien.Con]::SetConsoleMode($h, $m -bor 4) }
    } catch {}
    $pal = '1a1025', 'e0457b', '6fdcb0', 'ffb86c', '7b6cd9', 'ff79c6', '8be9fd', 'e6dcf0', '6b5a80', 'ff5c8a', 'a6ffcf', 'ffe08a', 'b4a7ff', 'ffb3e6', 'b8f4ff', 'fff5fb'
    $s = ''
    for ($i = 0; $i -lt 16; $i++) { $c = $pal[$i]; $s += osc "4;$i;rgb:$($c.Substring(0,2))/$($c.Substring(2,2))/$($c.Substring(4,2))" }
    $s += (osc '10;rgb:f3/e6/ff') + (osc '11;rgb:1a/10/25') + (osc '12;rgb:ff/79/c6')
    [Console]::Write($s)
    try {
        $Host.UI.RawUI.BackgroundColor = 'Black'
        $Host.UI.RawUI.ForegroundColor = 'Gray'
        $Host.UI.RawUI.WindowTitle = tr 'title'
    } catch {}
    Clear-Host
}
function unTheme {
    [Console]::Write((osc '104') + (osc '110') + (osc '111') + (osc '112'))
    try { $Host.UI.RawUI.WindowTitle = 'Windows PowerShell' } catch {}
}
function banner {
    $art = @'
  ____  _              _   __        _
 |  _ \(_) ___  _ __  (_) / _|_   _ | |
 | |_) | |/ _ \| '_ \ | || |_| | | || |
 |  __/| |  __/| | | || ||  _| |_| ||_|
 |_|   |_|\___||_| |_||_||_|  \__, |(_)
                              |___/
'@ -split "`r?`n"
    $cols = 'Magenta', 'Magenta', 'Red', 'Red', 'DarkMagenta', 'DarkMagenta'
    for ($i = 0; $i -lt $art.Count; $i++) { say $art[$i] $cols[$i] }
}
$themed = $false
if (-not $noTheme -and -not $list) { theme; $themed = $true }
function ask($q) {
    if ($yes) { say "$q [Y/n] y"; return $true }
    $r = Read-Host "$q [Y/n]"
    return ($r -eq '' -or $r -match '^[yY]')
}
function pause2 { if (-not $yes) { Read-Host (tr 'enter') | Out-Null } }

$appDir = Join-Path $homeDir 'app'
$rtDir = Join-Path $homeDir 'runtime'
$lnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Pienify!.lnk'

if ($uninstall) {
    $p = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($p) { [Environment]::SetEnvironmentVariable('Path', (($p -split ';') | Where-Object { $_ -and $_ -ne $appDir }) -join ';', 'User') }
    Remove-Item $lnk -Force -ErrorAction SilentlyContinue
    if (Test-Path $homeDir) { Remove-Item $homeDir -Recurse -Force }
    say ((tr 'removed') -f $homeDir) Green
    Read-Host (tr 'enter')
    exit
}

$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$winName = if ([int]$cv.CurrentBuild -ge 22000) { 'Windows 11' } else { 'Windows 10' }
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$sys = Get-PSDrive ($env:SystemDrive.TrimEnd(':'))
$free = [math]::Round($sys.Free / 1GB, 1)
$total = [math]::Round(($sys.Used + $sys.Free) / 1GB, 1)

if (-not $themed) { Clear-Host }
banner
say ''
say (tr 'tagline') Magenta
say (tr 'hello') DarkGray
say ''
say ((tr 'build') -f $winName, $cv.EditionID, $cv.DisplayVersion, $cv.CurrentBuild, $cv.UBR)
say ((tr 'disk') -f $env:SystemDrive, $free, $total, $ram)
function verOf($dir) { $f = Join-Path $dir 'VERSION'; if (Test-Path $f) { (Get-Content $f -Raw).Trim() } else { '0.0.0' } }
function newer($a, $b) { try { return [version]$a -gt [version]$b } catch { return $false } }
$srcVer = verOf $PSScriptRoot
say ((tr 'version') -f $srcVer) DarkGray
say ''

function verify($file, $sha) {
    $h = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
    if ($h -ne $sha) { throw "SHA256 mismatch for $(Split-Path $file -Leaf): $h" }
}
function installRuntime($dst) {
    $dl = Join-Path ([IO.Path]::GetTempPath()) "pienify-dl-$PID"
    New-Item -ItemType Directory -Force $dl | Out-Null
    try {
        $pz = Join-Path $dl 'python.zip'; $wz = Join-Path $dl 'wc.zip'
        say ((tr 'dlPython') -f $pyVer)
        Invoke-WebRequest $pyUrl -OutFile $pz -UseBasicParsing; verify $pz $pySha
        say ((tr 'dlCurses') -f $wcVer)
        Invoke-WebRequest $wcUrl -OutFile $wz -UseBasicParsing; verify $wz $wcSha
        $stage = "$dst.new"
        if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($pz, $stage)
        $z = [IO.Compression.ZipFile]::OpenRead($wz)
        try {
            foreach ($e in $z.Entries | Where-Object { $_.FullName -like '_curses*.pyd' }) {
                [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $stage $e.Name), $true)
            }
        } finally { $z.Dispose() }
        Set-Content (Join-Path $stage '.pienify-runtime') $rtTag -Encoding ascii
        if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
        Move-Item $stage $dst
        say ((tr 'rtReady') -f $dst) Green
    } finally { Remove-Item $dl -Recurse -Force -ErrorAction SilentlyContinue }
}

function installUpdate($m) {
    $dl = Join-Path ([IO.Path]::GetTempPath()) "pienify-up-$PID"
    New-Item -ItemType Directory -Force $dl | Out-Null
    try {
        $z = Join-Path $dl 'app.zip'
        say ((tr 'dlUpdate') -f $m.version)
        Invoke-WebRequest $m.zip -OutFile $z -UseBasicParsing
        if (-not $m.sha256) { throw 'update manifest has no sha256' }
        verify $z "$($m.sha256)".ToLower()
        $stage = Join-Path $dl 'app'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($z, $stage)
        foreach ($f in 'pien.py', 'bootstrap.ps1', 'VERSION', 'pienify') {
            if (-not (Test-Path (Join-Path $stage $f))) { throw "update archive has no $f" }
        }
        if ((verOf $stage) -ne "$($m.version)") { throw "archive says $(verOf $stage), manifest says $($m.version)" }
        [Environment]::CurrentDirectory = $dl
        Set-Location $dl
        Get-ChildItem $appDir -Force | Remove-Item -Recurse -Force
        Copy-Item (Join-Path $stage '*') $appDir -Recurse -Force
        say ((tr 'updated') -f $m.version) Green
    } finally {
        Set-Location ([IO.Path]::GetTempPath())
        Remove-Item $dl -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$tagFile = Join-Path $rtDir '.pienify-runtime'
$installed = (Test-Path $tagFile) -and ((Get-Content $tagFile -Raw).Trim() -eq $rtTag)
$mode = 'persistent'
$tmpRoot = $null

try {
    if (-not $installed) {
        say (tr 'needRt') Magenta
        say (tr 'keepOrTemp') DarkGray
        if (-not $temp -and (ask ((tr 'askRt') -f $pyVer, $homeDir))) {
            New-Item -ItemType Directory -Force $homeDir | Out-Null
            installRuntime $rtDir
        } else {
            $mode = 'temp'
            $tmpRoot = Join-Path ([IO.Path]::GetTempPath()) "Pienify-$PID"
            $rtDir = Join-Path $tmpRoot 'runtime'
            $appDir = Join-Path $tmpRoot 'app'
            New-Item -ItemType Directory -Force $tmpRoot | Out-Null
            installRuntime $rtDir
        }
    }
    if ($PSScriptRoot -eq $appDir -and $mode -eq 'persistent' -and -not $noUpdate -and $updateUrl) {
        $m = $null
        try { $m = Invoke-RestMethod $updateUrl -TimeoutSec 3 -UseBasicParsing } catch {}
        if ($m -and $m.version -and $m.zip -and (newer "$($m.version)" $srcVer)) {
            say ((tr 'newVer') -f $srcVer, $m.version) Magenta
            if ($m.notes) { say "  $($m.notes)" DarkGray }
            $ok = $false
            if (ask (tr 'askUpdate')) {
                try { installUpdate $m; $ok = $true } catch { say ((tr 'updFail') -f $srcVer, $_) Red }
            }
            if ($ok) {
                $na = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $appDir 'bootstrap.ps1'), '-homeDir', $homeDir, '-fresh', '-noUpdate', '-noElevate', '-updateUrl', $updateUrl)
                foreach ($sw in 'noTheme', 'list', 'dryRun', 'yes') { if ((Get-Variable $sw -ValueOnly)) { $na += "-$sw" } }
                if ($lang) { $na += '-lang', $lang }
                & powershell.exe @na
                return
            }
            say ''
        }
    }
    if ($PSScriptRoot -ne $appDir) {
        $oldVer = verOf $appDir
        if ($mode -eq 'persistent' -and (Test-Path (Join-Path $appDir 'pien.py')) -and $oldVer -ne $srcVer) {
            say ((tr 'appUpd') -f $oldVer, $srcVer, $PSScriptRoot) Magenta
        }
        if (Test-Path $appDir) { Get-ChildItem $appDir -Force | Remove-Item -Recurse -Force }
        New-Item -ItemType Directory -Force $appDir | Out-Null
        foreach ($f in $appItems) {
            $p = Join-Path $PSScriptRoot $f
            if (Test-Path $p) { Copy-Item $p $appDir -Recurse -Force }
        }
    }
    $py = Join-Path $rtDir 'python.exe'
    $pa = @('-I', '-B', '-X', 'utf8', (Join-Path $appDir 'pien.py'), '--home', $homeDir, '--mode', $mode)
    if ($list) { $pa += '--list' }
    if ($dryRun) { $pa += '--dry-run' }
    & $py @pa
    if ($list) { pause2 }
} catch {
    say ((tr 'error') -f $_) Red
    pause2
} finally {
    if ($tmpRoot) { Remove-Item $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue }
    if ($themed -and -not $fresh) { unTheme; Clear-Host }
}

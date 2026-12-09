import json, os, re, subprocess, tempfile, threading, time, winreg
from .config import HOME, MODE


HKLM, HKCU = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER


DW, SZ = winreg.REG_DWORD, winreg.REG_SZ


WOW = winreg.KEY_WOW64_64KEY


NOWIN = 0x08000000


def regGet(hive, path, name):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | WOW) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def regRaw(hive, path, name):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | WOW) as k:
            return winreg.QueryValueEx(k, name)
    except OSError:
        return None


def regSet(hive, path, name, typ, val):
    with winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE | WOW) as k:
        winreg.SetValueEx(k, name, 0, typ, val)


def regDel(hive, path, name):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE | WOW) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def regKeys(hive, path):
    out = []
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | WOW) as k:
            i = 0
            while True:
                try:
                    out.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return out


def regKeyExists(hive, path):
    try:
        winreg.OpenKey(hive, path, 0, winreg.KEY_READ | WOW).Close()
        return True
    except OSError:
        return False


def regDelTree(hive, path):
    for sub in regKeys(hive, path):
        regDelTree(hive, path + '\\' + sub)
    try:
        winreg.DeleteKeyEx(hive, path, WOW, 0)
    except FileNotFoundError:
        pass


def dec(b):
    for enc in ('utf-8', 'cp1252'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode('utf-8', 'replace')


def run(cmd, timeout=600):
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NOWIN)
    return r.returncode, dec(r.stdout), dec(r.stderr)


def ps(script, timeout=900):
    f = tempfile.NamedTemporaryFile('w', suffix='.ps1', delete=False, encoding='utf-8-sig')
    f.write("$ErrorActionPreference='Continue';$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + script)
    f.close()
    try:
        return run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', f.name], timeout)
    finally:
        os.unlink(f.name)


def q(s):
    return "'" + s.replace("'", "''") + "'"


def psOk(script, timeout=900):
    rc, o, e = ps(script, timeout)
    if rc != 0:
        raise RuntimeError((e or o).strip().splitlines()[-1] if (e or o).strip() else f'exit {rc}')
    warn = e.strip().splitlines()
    return warn[0][:120] if warn else ''


LIVE = {'line': '', 'pct': None}


UNITS = {'B': 1, 'KB': 1 << 10, 'MB': 1 << 20, 'GB': 1 << 30}


def liveLine(raw, tail):
    s = dec(raw).replace('\x00', '').strip()
    if not s:
        return
    m = re.search(r'([\d.]+)\s*(B|KB|MB|GB)\s*/\s*([\d.]+)\s*(B|KB|MB|GB)', s)
    if m and float(m[3]):
        LIVE['pct'] = min(100.0, float(m[1]) * UNITS[m[2]] * 100 / (float(m[3]) * UNITS[m[4]]))
    else:
        m = re.search(r'(\d{1,3}(?:\.\d+)?)\s*%', s)
        if m:
            LIVE['pct'] = min(100.0, float(m[1]))
    text = re.sub(r'[▀-▟■-◿#=\-\\|/]{3,}', '', s).strip()
    if re.search(r'[^\W\d_]{3}', text):
        LIVE['line'] = text
        tail.append(text)
        del tail[:-20]


def logCmd(cmd, rc, tail):
    if MODE != 'persistent':
        return
    try:
        os.makedirs(os.path.join(HOME, 'logs'), exist_ok=True)
        with open(os.path.join(HOME, 'logs', 'commands.log'), 'a', encoding='utf-8') as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {' '.join(cmd)} -> {rc}\n" + ''.join(f'    {l}\n' for l in tail))
    except OSError:
        pass


def runLive(cmd, timeout=1800):
    LIVE.update(line='', pct=None)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NOWIN)
    killer = threading.Timer(timeout, p.kill)
    killer.start()
    buf, tail = b'', []
    try:
        while True:
            ch = p.stdout.read1(512)
            if not ch:
                break
            parts = re.split(rb'[\r\n]', buf + ch)
            buf = parts.pop()
            for raw in parts:
                liveLine(raw, tail)
        liveLine(buf, tail)
        rc = p.wait()
        logCmd(cmd, rc, tail)
        return rc, tail
    finally:
        killer.cancel()


def runLiveOk(cmd, timeout=1800, ok=(0,)):
    rc, tail = runLive(cmd, timeout)
    if rc not in ok:
        raise RuntimeError((tail or [f'exit {rc}'])[-1][:160])


def runOk(cmd, timeout=600):
    rc, o, e = run(cmd, timeout)
    if rc != 0:
        raise RuntimeError(((e or o).strip().splitlines() or [f'exit {rc}'])[-1][:160])


P = {}


PROBE = r'''
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')
$r = [ordered]@{}
$r.appxLoc = @{}
$r.appxPfn = @{}
try {
    $pk = @(Get-AppxPackage -AllUsers:$admin -ErrorAction Stop)
    $r.appx = @($pk | ForEach-Object Name | Sort-Object -Unique)
    foreach ($p in $pk) {
        if ($p.InstallLocation) { $r.appxLoc[$p.Name] = "$($p.InstallLocation)" }
        if ($p.PackageFamilyName) { $r.appxPfn[$p.Name] = "$($p.PackageFamilyName)" }
    }
} catch { $r.appx = $null }
try { $r.caps = @(Get-WindowsCapability -Online -ErrorAction Stop | Where-Object State -eq 'Installed' | ForEach-Object { ($_.Name -split '~')[0] }) } catch { $r.caps = $null }
$r.feats = @{}
foreach ($f in 'Recall', 'SMB1Protocol', 'VirtualMachinePlatform') {
    try { $x = Get-WindowsOptionalFeature -Online -FeatureName $f -ErrorAction Stop; $r.feats[$f] = if ($x) { "$($x.State)" } else { 'Absent' } } catch { $r.feats[$f] = $null }
}
$r.tasks = @{}
foreach ($t in (Get-ScheduledTask -ErrorAction SilentlyContinue)) { $r.tasks[$t.TaskPath + $t.TaskName] = "$($t.State)" }
try { $r.fwPublic = "$((Get-NetFirewallProfile -Name Public -ErrorAction Stop).AllowInboundRules)" } catch { $r.fwPublic = $null }
try { $o = (dism.exe /Online /Get-ReservedStorageState /English) -join "`n"; $r.reserved = if ($o -match 'Reserved storage is (\w+)') { $Matches[1].ToLower() } else { $null } } catch { $r.reserved = $null }
$r.onedrive = (Test-Path "$env:LOCALAPPDATA\Microsoft\OneDrive\OneDrive.exe") -or (Test-Path "$env:ProgramFiles\Microsoft OneDrive\OneDrive.exe")
$r.rebootPending = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
$env:WSL_UTF8 = '1'
$wslExe = "$env:ProgramFiles\WSL\wsl.exe"
$r.wsl = Test-Path $wslExe
$r.wslDistros = $null
if ($r.wsl) { try { $r.wslDistros = @(& $wslExe --list --quiet 2>$null | ForEach-Object { ("$_" -replace "`0", '').Trim() } | Where-Object { $_ }) } catch {} }
$r | ConvertTo-Json -Depth 4 -Compress
'''


def probe():
    rc, o, e = ps(PROBE, 600)
    lines = [l for l in o.strip().splitlines() if l.startswith('{')]
    P.clear()
    try:
        P.update(json.loads(lines[-1]) if lines else {})
    except ValueError:
        pass

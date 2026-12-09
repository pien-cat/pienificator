import ctypes, json, os, re, shutil, time, urllib.request, winreg
from . import journal
from .config import APPDIR, DRY, HOME, KEEP, LNK, MODE
from .lang import T, tw
from .journal import pfnGuess, regRestore, regSnap, storeInstall
from .sysutil import DW, HKCU, HKLM, LIVE, P, SZ, psOk, q, regDel, regDelTree, regGet, regKeyExists, regKeys, regSet, run, runLiveOk, runOk


WU = r'SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'


SVC = 'SYSTEM\\CurrentControlSet\\Services\\'


NETBT = r'SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces'


CTXMENU = r'Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'


NA = 'na'


CATALOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'catalog')


HIVES = {'HKLM': HKLM, 'HKCU': HKCU}


TYPES = {'dword': DW, 'sz': SZ, 'expand': winreg.REG_EXPAND_SZ}


class Tw:
    def __init__(s, cat, name, check, on, off=None, rec=True, risk=0, reboot=False, action=False, snap=None, restore=None):
        s.cat, s.name, s.check, s.on, s.off = cat, name, check, on, off
        s.rec, s.risk, s.reboot, s.action = rec, risk, reboot, action
        s.snap, s.restore = snap, restore
        s.state = s.pkg = s.exe = s.suffix = None
        s.tags = set()
        s.section, s.group, s.requires, s.icon = 'cleaning', None, None, None
        s.tr()

    def tr(s):
        d = tw(f'{s.cat}/{s.name}')
        s.label = d.get('name', s.name)
        s.desc = ' '.join(x for x in (d.get('desc', '').replace('{appdir}', APPDIR), T(s.suffix[0], **s.suffix[1]) if s.suffix else '') if x)

    def refresh(s):
        if s.action:
            s.state = None
            return
        try:
            s.state = s.check()
        except Exception:
            s.state = None


def R(hive, path, name, on, off=None, typ=DW):
    return (hive, path, name, on, off, typ)


def regTw(cat, name, vals, **kw):
    def check():
        return all(regGet(h, p, n) is not None and str(regGet(h, p, n)) == str(v) for h, p, n, v, _, _ in vals)

    def on():
        for h, p, n, v, _, t in vals:
            regSet(h, p, n, t, v)

    def off():
        for h, p, n, _, o, t in vals:
            regDel(h, p, n) if o is None else regSet(h, p, n, t, o)

    items = [(h, p, n) for h, p, n, _, _, _ in vals]
    return Tw(cat, name, check, on, off, snap=lambda: regSnap(items), restore=regRestore, **kw)


def regItemsTw(cat, name, check, on, off, items, **kw):
    return Tw(cat, name, check, on, off, snap=lambda: regSnap(items()), restore=regRestore, **kw)


def svcSet(name, mode):
    rc, _, _ = run(['sc.exe', 'config', name, 'start=', mode])
    if rc != 0:
        regSet(HKLM, SVC + name, 'Start', DW, {'auto': 2, 'delayed-auto': 2, 'demand': 3, 'disabled': 4}[mode])
        if mode == 'delayed-auto':
            regSet(HKLM, SVC + name, 'DelayedAutostart', DW, 1)
    if mode == 'disabled':
        run(['sc.exe', 'stop', name])


def svcTw(cat, name, svcs, **kw):
    def check():
        st = [regGet(HKLM, SVC + s, 'Start') for s, _ in svcs]
        st = [x for x in st if x is not None]
        return NA if not st else all(x == 4 for x in st)

    def on():
        for s, _ in svcs:
            if regGet(HKLM, SVC + s, 'Start') is not None:
                svcSet(s, 'disabled')

    def off():
        for s, d in svcs:
            if regGet(HKLM, SVC + s, 'Start') is not None:
                svcSet(s, d)

    def snap():
        out = []
        for s, _ in svcs:
            st = regGet(HKLM, SVC + s, 'Start')
            if st is not None:
                out.append({'name': s, 'start': st, 'delayed': regGet(HKLM, SVC + s, 'DelayedAutostart') or 0,
                            'running': 'RUNNING' in run(['sc.exe', 'query', s])[1]})
        return out

    def restore(data):
        for d in data:
            s, st = d['name'], d['start']
            mode = {2: 'delayed-auto' if d.get('delayed') else 'auto', 3: 'demand', 4: 'disabled'}.get(st)
            if mode:
                svcSet(s, mode)
            else:
                regSet(HKLM, SVC + s, 'Start', DW, st)
            if d.get('running'):
                run(['sc.exe', 'start', s])

    return Tw(cat, name, check, on, off, snap=snap, restore=restore, **kw)


def taskTw(cat, name, tasks, **kw):
    def check():
        t = P.get('tasks')
        if t is None:
            return None
        st = [t[x] for x in tasks if x in t]
        return NA if not st else all(x == 'Disabled' for x in st)

    def mk(verb, only=None):
        def f():
            lines = []
            for x in tasks if only is None else only:
                i = x.rindex('\\') + 1
                lines.append(f"{verb}-ScheduledTask -TaskPath {q(x[:i])} -TaskName {q(x[i:])} -ErrorAction SilentlyContinue | Out-Null")
            return psOk('\n'.join(lines)) if lines else ''
        return f

    def restore(data):
        return mk('Enable', [x for x in tasks if data.get(x, 'Ready') != 'Disabled'])()

    return Tw(cat, name, check, mk('Disable'), mk('Enable'), snap=lambda: {x: (P.get('tasks') or {}).get(x) for x in tasks}, restore=restore, **kw)


def appxTw(cat, pkg, name, **kw):
    def check():
        a = P.get('appx')
        return None if a is None else pkg not in a

    def on():
        return psOk(f"$k={q(KEEP)}\n"
                    f"Get-AppxPackage -AllUsers {q(pkg)} | Where-Object Name -notmatch $k | ForEach-Object {{ Remove-AppxPackage -Package $_.PackageFullName -AllUsers -ErrorAction Stop }}\n"
                    f"Get-AppxProvisionedPackage -Online -ErrorAction SilentlyContinue | Where-Object {{ $_.DisplayName -eq {q(pkg)} }} | ForEach-Object {{ Remove-AppxProvisionedPackage -Online -AllUsers -PackageName $_.PackageName -ErrorAction SilentlyContinue | Out-Null }}")

    t = Tw(cat, name, check, on, lambda: storeInstall(pfnGuess(pkg)),
           snap=lambda: {'pfns': pfnGuess(pkg)}, restore=lambda data: storeInstall(data.get('pfns') or pfnGuess(pkg)), **kw)
    t.pkg = pkg
    t.suffix = ('appx.desc', {'pkg': pkg})
    t.tr()
    return t


SERVICING = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Servicing'


def capAdd(cap):
    prev = regSnap([(HKLM, SERVICING, 'RepairContentServerSource')])
    regSet(HKLM, SERVICING, 'RepairContentServerSource', DW, 2)
    try:
        return psOk(f"$c = Get-WindowsCapability -Online | Where-Object {{ $_.State -ne 'Installed' -and $_.Name -like {q(cap + '*')} }} | Select-Object -First 1\n"
                    "if (-not $c) { throw 'capability not offered by this Windows build' }\n$c | Add-WindowsCapability -Online | Out-Null", 3600)
    finally:
        regRestore(prev)


def capTw(cat, cap, name, **kw):
    def check():
        c = P.get('caps')
        return None if c is None else not any(x.startswith(cap) for x in c)

    def on():
        return psOk(f"Get-WindowsCapability -Online | Where-Object {{ $_.State -eq 'Installed' -and $_.Name -like {q(cap + '*')} }} | Remove-WindowsCapability -Online | Out-Null", 1800)

    t = Tw(cat, name, check, on, lambda: capAdd(cap), **kw)
    t.suffix = ('cap.desc', {})
    t.tr()
    return t


def featTw(cat, feat, name, **kw):
    def check():
        s = (P.get('feats') or {}).get(feat)
        if s is None:
            return None
        return NA if s == 'Absent' else s.startswith('Disabled')

    def on():
        return psOk(f"Disable-WindowsOptionalFeature -Online -FeatureName {feat} -NoRestart | Out-Null", 1800)

    def off():
        return psOk(f"Enable-WindowsOptionalFeature -Online -FeatureName {feat} -NoRestart -All | Out-Null", 1800)

    def restore(data):
        return off() if str(data).startswith('Enabled') else ''

    return Tw(cat, name, check, on, off, reboot=True, snap=lambda: (P.get('feats') or {}).get(feat), restore=restore, **kw)


UNINST = [(HKLM, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'), (HKLM, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
          (HKCU, r'Software\Microsoft\Windows\CurrentVersion\Uninstall')]


def installed(pattern):
    rx = re.compile(pattern, re.I)
    for h, p in UNINST:
        for k in regKeys(h, p):
            if rx.search(str(regGet(h, p + '\\' + k, 'DisplayName') or '')):
                ico = str(regGet(h, p + '\\' + k, 'DisplayIcon') or '').split(',')[0].strip('" ')
                return ico if ico.lower().endswith(('.exe', '.ico', '.dll')) and os.path.isfile(ico) else True
    return False


def wingetTw(cat, wid, match, name, **kw):
    def cmd(verb, *extra):
        return lambda: runLiveOk(['winget', verb, '--id', wid, '-e', '--source', 'winget', '--silent', '--disable-interactivity',
                                  '--accept-source-agreements', *extra], 1800)

    def check():
        r = installed(match)
        if isinstance(r, str) and not (t.exe and os.path.isfile(t.exe)):
            t.exe = r
        return bool(r)

    t = Tw(cat, name, check, cmd('install', '--accept-package-agreements'), cmd('uninstall'), **kw)
    t.suffix = ('winget.desc', {})
    t.tr()
    return t


os.environ.setdefault('WSL_UTF8', '1')


STARTMENU = [os.path.join(os.environ.get('ProgramData', r'C:\ProgramData'), r'Microsoft\Windows\Start Menu\Programs'),
             os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs')]


LNKBAK = os.path.join(HOME, 'backup', 'startmenu')


def runRc(cmd, timeout=1800, ok=(0, 3010)):
    runLiveOk(cmd, timeout, ok)


def wslState():
    if not P.get('wsl') and 'MicrosoftCorporationII.WindowsSubsystemForLinux' not in (P.get('appx') or []):
        return False
    if P.get('rebootPending') or (P.get('feats') or {}).get('VirtualMachinePlatform') not in (None, 'Enabled'):
        return None
    return True


def distroTw(cat, distro, name, **kw):
    def check():
        d = P.get('wslDistros')
        return d is not None and distro.lower() in (x.lower() for x in d)

    def on():
        runRc(['wsl.exe', '--install', '-d', distro, '--no-launch', '--web-download'])
        rc, o, e = run(['wsl.exe', '-l', '-q'])
        P['wslDistros'] = [x.strip() for x in (o + e).replace('\x00', '').splitlines() if x.strip()] if rc == 0 else []
        if not check():
            raise RuntimeError(T('err.distro', name=distro, e=LIVE['line'] or f'wsl exit {rc}'))

    t = Tw(cat, name, check, on, lambda: runRc(['wsl.exe', '--unregister', distro]), **kw)
    t.suffix = ('wsl.distro.desc', {})
    t.tr()
    return t


def wslLinks():
    return [os.path.join(r, f) for b in STARTMENU for r, _, fs in os.walk(b) for f in fs if f.lower().startswith('wsl settings') and f.lower().endswith('.lnk')]


def wslLinksHidden():
    return [os.path.join(r, f) for r, _, fs in os.walk(LNKBAK) for f in fs if f.lower().endswith('.lnk')]


def wslLinksMove(hide):
    for i, b in enumerate(STARTMENU):
        bak = os.path.join(LNKBAK, str(i))
        src, dst = (b, bak) if hide else (bak, b)
        for f in (wslLinks() if hide else wslLinksHidden()):
            if f.startswith(src + os.sep):
                to = os.path.join(dst, os.path.relpath(f, src))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.move(f, to)


RUNKEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


def agentTw(cat, name, file, url, **kw):
    stem = os.path.splitext(file)[0]
    home = os.path.join(os.environ.get('LOCALAPPDATA', ''), stem)
    exe = os.path.join(home, file)

    def on():
        os.makedirs(home, exist_ok=True)
        local = os.path.join(HOME, file)
        if os.path.isfile(local):
            shutil.copyfile(local, exe)
        else:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Pienify'}), timeout=60) as r:
                    data = r.read()
                if data[:2] != b'MZ':
                    raise ValueError('not a Windows executable')
            except (OSError, ValueError) as e:
                raise RuntimeError(T('err.agentDl', e=e)) from e
            with open(exe, 'wb') as f:
                f.write(data)
        regSet(HKCU, RUNKEY, stem, SZ, f'"{exe}"')
        run(['explorer.exe', exe])

    def off():
        run(['taskkill.exe', '/f', '/im', file])
        regDel(HKCU, RUNKEY, stem)
        shutil.rmtree(home, ignore_errors=True)

    t = Tw(cat, name, lambda: os.path.isfile(exe) and regGet(HKCU, RUNKEY, stem) is not None, on, off, **kw)
    t.exe = exe
    t.suffix = ('agent.desc', {})
    t.tr()
    return t


def actionTw(cat, name, fn, **kw):
    return Tw(cat, name, None, fn, None, action=True, **kw)


def netbiosCheck():
    ifs = regKeys(HKLM, NETBT)
    return NA if not ifs else all(regGet(HKLM, NETBT + '\\' + i, 'NetbiosOptions') == 2 for i in ifs)


def netbiosSet(v):
    def f():
        for i in regKeys(HKLM, NETBT):
            regSet(HKLM, NETBT + '\\' + i, 'NetbiosOptions', DW, v)
    return f


def hiberCheck():
    v = regGet(HKLM, r'SYSTEM\CurrentControlSet\Control\Power', 'HibernateEnabled')
    if v is None:
        v = regGet(HKLM, r'SYSTEM\CurrentControlSet\Control\Power', 'HibernateEnabledDefault')
    return None if v is None else v == 0


def wuBlockCheck():
    return (regGet(HKLM, WU, 'WUServer') == 'http://127.0.0.1:1' and regGet(HKLM, WU + r'\AU', 'UseWUServer') == 1
            and regGet(HKLM, WU + r'\AU', 'NoAutoUpdate') == 1 and regGet(HKLM, WU, 'DoNotConnectToWindowsUpdateInternetLocations') is None)


def wuBlockOn():
    regDel(HKLM, WU, 'DoNotConnectToWindowsUpdateInternetLocations')
    regDel(HKLM, WU, 'UpdateServiceUrlAlternate')
    for n in ('WUServer', 'WUStatusServer'):
        regSet(HKLM, WU, n, SZ, 'http://127.0.0.1:1')
    regSet(HKLM, WU, 'SetDisableUXWUAccess', DW, 1)
    for n in ('UseWUServer', 'NoAutoUpdate', 'NoAutoRebootWithLoggedOnUsers'):
        regSet(HKLM, WU + r'\AU', n, DW, 1)
    psOk("Get-NetFirewallRule -Group 'Block WU' -ErrorAction SilentlyContinue | Remove-NetFirewallRule")


def wuBlockOff():
    for n in ('WUServer', 'WUStatusServer', 'SetDisableUXWUAccess', 'DoNotConnectToWindowsUpdateInternetLocations', 'UpdateServiceUrlAlternate'):
        regDel(HKLM, WU, n)
    for n in ('UseWUServer', 'NoAutoUpdate', 'NoAutoRebootWithLoggedOnUsers'):
        regDel(HKLM, WU + r'\AU', n)


def pathGet():
    try:
        with winreg.OpenKey(HKCU, 'Environment', 0, winreg.KEY_READ) as k:
            return winreg.QueryValueEx(k, 'Path')
    except OSError:
        return '', winreg.REG_EXPAND_SZ


def pathPut(parts, typ):
    regSet(HKCU, 'Environment', 'Path', typ, ';'.join(parts))
    r = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, 'Environment', 0x0002, 5000, ctypes.byref(r))


def pathCheck():
    v, _ = pathGet()
    return APPDIR.lower() in [x.lower().rstrip('\\') for x in v.split(';') if x]


def pathOn():
    v, t = pathGet()
    parts = [x for x in v.split(';') if x]
    if APPDIR.lower() not in [x.lower().rstrip('\\') for x in parts]:
        parts.append(APPDIR)
    pathPut(parts, t)


def pathOff():
    v, t = pathGet()
    pathPut([x for x in v.split(';') if x and x.lower().rstrip('\\') != APPDIR.lower()], t)


def lnkOn():
    return psOk(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(LNK)})\n"
                f"$s.TargetPath={q(os.path.join(APPDIR, 'pien.cmd'))}\n$s.WorkingDirectory={q(APPDIR)}\n"
                "$s.IconLocation=\"$env:SystemRoot\\System32\\imageres.dll,109\"\n$s.Description='Pienify!'\n$s.Save()")


def lnkOff():
    if os.path.exists(LNK):
        os.remove(LNK)


def oneDriveOff():
    return psOk("Get-Process OneDrive -ErrorAction SilentlyContinue | Stop-Process -Force\n"
                "$od = @(\"$env:SystemRoot\\System32\\OneDriveSetup.exe\", \"$env:SystemRoot\\SysWOW64\\OneDriveSetup.exe\") | Where-Object { Test-Path $_ } | Select-Object -First 1\n"
                "if ($od) { Start-Process $od '/uninstall' -Wait } else { winget uninstall --id Microsoft.OneDrive -e --silent --accept-source-agreements | Out-Null }", 900)


def wuCacheClean():
    run(['net.exe', 'stop', 'wuauserv', '/y'])
    run(['net.exe', 'stop', 'bits', '/y'])
    d = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'SoftwareDistribution', 'Download')
    freed = 0
    for e in os.scandir(d) if os.path.isdir(d) else []:
        try:
            if e.is_dir(follow_symlinks=False):
                freed += sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(e.path) for f in fs)
                shutil.rmtree(e.path)
            else:
                freed += e.stat().st_size
                os.remove(e.path)
        except OSError:
            pass
    return T('note.freed', mb=f'{freed / 1048576:.0f}')


WU_ITEMS = [(HKLM, WU, n) for n in ('DoNotConnectToWindowsUpdateInternetLocations', 'UpdateServiceUrlAlternate', 'WUServer', 'WUStatusServer', 'SetDisableUXWUAccess')] \
    + [(HKLM, WU + r'\AU', n) for n in ('UseWUServer', 'NoAutoUpdate', 'NoAutoRebootWithLoggedOnUsers')]


def dism(*a):
    return lambda: runOk(['dism.exe', '/Online', *a, '/English'], 3600)


CUSTOM = {
    'Classic context menu': lambda c, n, **kw: Tw(
        c, n, lambda: regGet(HKCU, CTXMENU + r'\InprocServer32', '') == '',
        lambda: regSet(HKCU, CTXMENU + r'\InprocServer32', '', SZ, ''), lambda: regDelTree(HKCU, CTXMENU),
        snap=lambda: {'key': regKeyExists(HKCU, CTXMENU), 'val': regSnap([(HKCU, CTXMENU + r'\InprocServer32', '')])},
        restore=lambda d: regRestore(d['val']) if d['key'] else regDelTree(HKCU, CTXMENU), **kw),
    'Block Windows Update (Store-safe)': lambda c, n, **kw: regItemsTw(c, n, wuBlockCheck, wuBlockOn, wuBlockOff, lambda: WU_ITEMS, **kw),
    'Clean update download cache': lambda c, n, **kw: actionTw(c, n, wuCacheClean, **kw),
    'NetBIOS over TCP/IP off': lambda c, n, **kw: regItemsTw(
        c, n, netbiosCheck, netbiosSet(2), netbiosSet(0), lambda: [(HKLM, NETBT + '\\' + i, 'NetbiosOptions') for i in regKeys(HKLM, NETBT)], **kw),
    'Public network: block all inbound': lambda c, n, **kw: Tw(
        c, n, lambda: None if P.get('fwPublic') is None else P.get('fwPublic') == 'False',
        lambda: psOk('Set-NetFirewallProfile -Profile Public -AllowInboundRules False'),
        lambda: psOk('Set-NetFirewallProfile -Profile Public -AllowInboundRules NotConfigured'), snap=lambda: P.get('fwPublic'),
        restore=lambda d: psOk(f"Set-NetFirewallProfile -Profile Public -AllowInboundRules {d if d in ('True', 'False', 'NotConfigured') else 'NotConfigured'}"), **kw),
    'Hibernation off': lambda c, n, **kw: Tw(
        c, n, hiberCheck, lambda: runOk(['powercfg.exe', '/h', 'off']), lambda: runOk(['powercfg.exe', '/h', 'on']),
        snap=lambda: hiberCheck() is False, restore=lambda d: runOk(['powercfg.exe', '/h', 'on']) if d else None, **kw),
    'Reserved storage off': lambda c, n, **kw: Tw(
        c, n, lambda: None if P.get('reserved') is None else P.get('reserved') == 'disabled',
        dism('/Set-ReservedStorageState', '/State:Disabled'), dism('/Set-ReservedStorageState', '/State:Enabled'),
        snap=lambda: P.get('reserved'), restore=lambda d: dism('/Set-ReservedStorageState', '/State:Enabled')() if d == 'enabled' else None, **kw),
    'WinSxS cleanup + ResetBase': lambda c, n, **kw: actionTw(c, n, dism('/Cleanup-Image', '/StartComponentCleanup', '/ResetBase'), **kw),
    'Remove OneDrive': lambda c, n, **kw: Tw(
        c, n, lambda: not P.get('onedrive', True), oneDriveOff,
        lambda: runOk(['winget', 'install', '--id', 'Microsoft.OneDrive', '-e', '--source', 'winget', '--accept-package-agreements',
                       '--accept-source-agreements', '--disable-interactivity', '--silent'], 1800), **kw),
    '"pien" command': lambda c, n, **kw: Tw(c, n, pathCheck, pathOn, pathOff, **kw),
    'Start menu shortcut': lambda c, n, **kw: Tw(c, n, lambda: os.path.exists(LNK), lnkOn, lnkOff, **kw),
    'WSL': lambda c, n, **kw: Tw(c, n, wslState, lambda: runRc(['wsl.exe', '--install', '--no-distribution', '--web-download']),
                                 lambda: runRc(['wsl.exe', '--uninstall']), **kw),
    'Hide WSL Settings': lambda c, n, **kw: Tw(c, n, lambda: False if wslLinks() else (True if wslLinksHidden() else NA),
                                               lambda: wslLinksMove(True), lambda: wslLinksMove(False), **kw),
}


def fromEntry(cat, e):
    n, ty = e['name'], e['type']
    kw = {k: e[k] for k in ('rec', 'risk', 'reboot') if k in e}
    if ty == 'reg':
        return regTw(cat, n, [R(HIVES[v[0]], v[1], v[2], v[3], v[4] if len(v) > 4 else None, TYPES[v[5]] if len(v) > 5 else DW) for v in e['vals']], **kw)
    if ty == 'svc':
        return svcTw(cat, n, list(e['svcs'].items()), **kw)
    if ty == 'task':
        return taskTw(cat, n, e['tasks'], **kw)
    if ty == 'appx':
        return appxTw(cat, e['pkg'], n, **kw)
    if ty == 'cap':
        return capTw(cat, e['cap'], n, **kw)
    if ty == 'feat':
        return featTw(cat, e['feature'], n, **kw)
    if ty == 'wsl-distro':
        return distroTw(cat, e['distro'], n, **kw)
    if ty == 'agent':
        return agentTw(cat, n, e['file'], e['url'], **kw)
    if ty == 'winget':
        return wingetTw(cat, e['id'], e['match'], n, **kw)
    if ty == 'code':
        return CUSTOM[n](cat, n, **kw)
    raise ValueError(f'unknown tweak type {ty!r}')


def build():
    out = []
    for f in sorted(os.listdir(CATALOG)) if os.path.isdir(CATALOG) else []:
        if not f.endswith('.json'):
            continue
        with open(os.path.join(CATALOG, f), encoding='utf-8-sig') as fh:
            c = json.load(fh)
        if c.get('persistent') and MODE != 'persistent':
            continue
        for e in c['tweaks']:
            try:
                t = fromEntry(c['cat'], e)
            except (KeyError, IndexError, TypeError, ValueError) as x:
                raise ValueError(f"catalog/{f}: {e.get('name', '?')}: {x!r}") from x
            t.tags = set(c.get('tags', [])) | set(e.get('tags', []))
            t.section, t.group, t.requires, t.icon = c.get('section', 'cleaning'), e.get('group'), e.get('requires'), e.get('icon')
            exe = e.get('exe') or c.get('exe')
            if exe:
                t.exe = os.path.expandvars(exe)
            out.append(t)
    return out


def doApply(t, want):
    if DRY:
        time.sleep(0.25)
        return T('note.dry')
    notes = []
    if want:
        if not t.action:
            notes.append(journal.restorePoint())
        if t.snap and journal.get(t) is None:
            journal.put(t, t.snap())
        notes.append(t.on() or '')
    else:
        data = journal.get(t)
        if data is not None and t.restore:
            notes.append(t.restore(data) or T('note.restored'))
        else:
            notes.append(t.off() or (T('note.default') if t.snap else ''))
        journal.drop(t)
    return '; '.join(n for n in notes if n)

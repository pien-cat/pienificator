import ctypes, os, shutil, time, winreg
from . import journal
from .config import APPDIR, DRY, KEEP, LNK, MODE
from .journal import pfnGuess, regRestore, regSnap, storeInstall
from .sysutil import DW, HKCU, HKLM, P, SZ, psOk, q, regDel, regDelTree, regGet, regKeyExists, regKeys, regSet, run, runOk


ADV = r'Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'


CDM = r'Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'


WU = r'SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'


SVC = 'SYSTEM\\CurrentControlSet\\Services\\'


NETBT = r'SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces'


CTXMENU = r'Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'


NA = 'na'


class Tw:
    def __init__(s, cat, name, desc, check, on, off=None, rec=True, risk=0, reboot=False, action=False, snap=None, restore=None):
        s.cat, s.name, s.desc, s.check, s.on, s.off = cat, name, desc, check, on, off
        s.rec, s.risk, s.reboot, s.action = rec, risk, reboot, action
        s.snap, s.restore = snap, restore
        s.state = s.pkg = s.exe = None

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


def regTw(cat, name, desc, vals, **kw):
    def check():
        return all(regGet(h, p, n) is not None and str(regGet(h, p, n)) == str(v) for h, p, n, v, _, _ in vals)

    def on():
        for h, p, n, v, _, t in vals:
            regSet(h, p, n, t, v)

    def off():
        for h, p, n, _, o, t in vals:
            regDel(h, p, n) if o is None else regSet(h, p, n, t, o)

    items = [(h, p, n) for h, p, n, _, _, _ in vals]
    return Tw(cat, name, desc, check, on, off, snap=lambda: regSnap(items), restore=regRestore, **kw)


def regItemsTw(cat, name, desc, check, on, off, items, **kw):
    return Tw(cat, name, desc, check, on, off, snap=lambda: regSnap(items()), restore=regRestore, **kw)


def svcSet(name, mode):
    rc, _, _ = run(['sc.exe', 'config', name, 'start=', mode])
    if rc != 0:
        regSet(HKLM, SVC + name, 'Start', DW, {'auto': 2, 'delayed-auto': 2, 'demand': 3, 'disabled': 4}[mode])
        if mode == 'delayed-auto':
            regSet(HKLM, SVC + name, 'DelayedAutostart', DW, 1)
    if mode == 'disabled':
        run(['sc.exe', 'stop', name])


def svcTw(cat, name, desc, svcs, **kw):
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

    return Tw(cat, name, desc, check, on, off, snap=snap, restore=restore, **kw)


def taskTw(cat, name, desc, tasks, **kw):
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

    return Tw(cat, name, desc, check, mk('Disable'), mk('Enable'), snap=lambda: {x: (P.get('tasks') or {}).get(x) for x in tasks}, restore=restore, **kw)


def appxTw(pkg, name, desc='', **kw):
    def check():
        a = P.get('appx')
        return None if a is None else pkg not in a

    def on():
        return psOk(f"$k={q(KEEP)}\n"
                    f"Get-AppxPackage -AllUsers {q(pkg)} | Where-Object Name -notmatch $k | ForEach-Object {{ Remove-AppxPackage -Package $_.PackageFullName -AllUsers -ErrorAction Stop }}\n"
                    f"Get-AppxProvisionedPackage -Online -ErrorAction SilentlyContinue | Where-Object {{ $_.DisplayName -eq {q(pkg)} }} | ForEach-Object {{ Remove-AppxProvisionedPackage -Online -AllUsers -PackageName $_.PackageName -ErrorAction SilentlyContinue | Out-Null }}")

    d = (desc + ' ' if desc else '') + f'Removes {pkg} for all users. Undo reinstalls it from the Microsoft Store (internet needed; packages that are not in the Store stay removed).'
    t = Tw('Apps', name, d, check, on, lambda: storeInstall(pfnGuess(pkg)),
           snap=lambda: {'pfns': pfnGuess(pkg)}, restore=lambda data: storeInstall(data.get('pfns') or pfnGuess(pkg)), **kw)
    t.pkg = pkg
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


def capTw(cap, name, desc='', **kw):
    def check():
        c = P.get('caps')
        return None if c is None else not any(x.startswith(cap) for x in c)

    def on():
        return psOk(f"Get-WindowsCapability -Online | Where-Object {{ $_.State -eq 'Installed' -and $_.Name -like {q(cap + '*')} }} | Remove-WindowsCapability -Online | Out-Null", 1800)

    d = (desc + ' ' if desc else '') + 'Windows capability. Undo downloads it again straight from Windows Update, past the WSUS block (internet needed).'
    return Tw('Components', name, d, check, on, lambda: capAdd(cap), **kw)


def featTw(cat, feat, name, desc, **kw):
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

    return Tw(cat, name, desc, check, on, off, reboot=True, snap=lambda: (P.get('feats') or {}).get(feat), restore=restore, **kw)


def actionTw(cat, name, desc, fn, **kw):
    return Tw(cat, name, desc, None, fn, None, action=True, **kw)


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
    return f'freed {freed / 1048576:.0f} MB'


def build():
    T = []
    A = T.append

    for pkg, name, rec in [
        ('Microsoft.Copilot', 'Copilot app', True), ('Microsoft.Windows.Ai.Copilot.Provider', 'Copilot provider', True),
        ('Microsoft.BingNews', 'News (Bing)', True), ('Microsoft.BingWeather', 'Weather (Bing)', True), ('Microsoft.BingSearch', 'Bing Search', True),
        ('Microsoft.GetHelp', 'Get Help', True), ('Microsoft.Getstarted', 'Tips', True), ('Microsoft.MicrosoftOfficeHub', 'Microsoft 365 hub', True),
        ('Microsoft.MicrosoftSolitaireCollection', 'Solitaire Collection', True), ('Microsoft.People', 'People', True),
        ('Microsoft.PowerAutomateDesktop', 'Power Automate', True), ('Microsoft.Todos', 'Microsoft To Do', True),
        ('Microsoft.WindowsFeedbackHub', 'Feedback Hub', True), ('Microsoft.WindowsMaps', 'Maps', True), ('Microsoft.YourPhone', 'Phone Link', True),
        ('Microsoft.ZuneVideo', 'Movies & TV', True), ('Microsoft.549981C3F5F10', 'Cortana', True), ('Microsoft.OutlookForWindows', 'New Outlook', True),
        ('Microsoft.windowscommunicationsapps', 'Mail & Calendar', True), ('Microsoft.Windows.DevHome', 'Dev Home', True),
        ('Microsoft.GamingApp', 'Xbox app', True), ('Microsoft.XboxGamingOverlay', 'Xbox Game Bar', True), ('Microsoft.XboxGameOverlay', 'Xbox Game Overlay', True),
        ('Microsoft.XboxSpeechToTextOverlay', 'Xbox Speech-to-Text', True), ('Microsoft.Xbox.TCUI', 'Xbox TCUI', True),
        ('Microsoft.MixedReality.Portal', 'Mixed Reality Portal', True), ('Microsoft.SkypeApp', 'Skype', True), ('Microsoft.MicrosoftJournal', 'Journal', True),
        ('Microsoft.Edge.GameAssist', 'Edge Game Assist', True), ('MicrosoftCorporationII.QuickAssist', 'Quick Assist', True),
        ('MicrosoftCorporationII.MicrosoftFamily', 'Family Safety', True), ('MicrosoftWindows.CrossDevice', 'Cross Device', True),
        ('MicrosoftWindows.Client.WebExperience', 'Widgets', True), ('Clipchamp.Clipchamp', 'Clipchamp', True),
        ('MSTeams', 'Teams', True), ('MicrosoftTeams', 'Teams (classic)', True),
        ('Microsoft.ZuneMusic', 'Media Player', False), ('Microsoft.WindowsSoundRecorder', 'Sound Recorder', False),
        ('Microsoft.WindowsAlarms', 'Clock', False), ('Microsoft.MicrosoftStickyNotes', 'Sticky Notes', False),
        ('AppUp.IntelArcSoftware', 'Intel Arc Software', False), ('RealtekSemiconductorCorp.RealtekAudioControl', 'Realtek Audio Control', False),
        ('SynapticsIncorporated.SynapticsUtilities', 'Synaptics Utilities', False),
        ('DolbyLaboratories.DolbyAccess', 'Dolby Access', False),
    ]:
        A(appxTw(pkg, name, 'Vendor tool, drivers stay.' if not pkg.startswith('Microsoft') and pkg.split('.')[0] in ('AppUp', 'RealtekSemiconductorCorp', 'SynapticsIncorporated', 'DolbyLaboratories') else '', rec=rec))

    c = 'Copilot & AI'
    A(regTw(c, 'Turn off Windows Copilot', 'Copilot policy for machine and user, hides the taskbar button.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot', 'TurnOffWindowsCopilot', 1),
             R(HKCU, r'Software\Policies\Microsoft\Windows\WindowsCopilot', 'TurnOffWindowsCopilot', 1),
             R(HKCU, ADV, 'ShowCopilotButton', 0)]))
    A(regTw(c, 'Block Recall snapshots', 'No screen snapshots, Recall cannot be enabled.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\WindowsAI', 'DisableAIDataAnalysis', 1),
             R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\WindowsAI', 'AllowRecallEnablement', 0)]))
    A(regTw(c, 'Turn off Click to Do', 'No AI actions overlay on screen content.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\WindowsAI', 'DisableClickToDo', 1)]))
    A(featTw(c, 'Recall', 'Disable Recall component', 'Turns off the Recall optional feature itself.'))
    A(regTw(c, 'No AI in Paint', 'Cocreator, generative fill and image creator off.',
            [R(HKLM, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Paint', n, 1) for n in ('DisableCocreator', 'DisableGenerativeFill', 'DisableImageCreator')]))
    A(regTw(c, 'No AI in Notepad', 'Rewrite / summarize features off.',
            [R(HKLM, r'SOFTWARE\Policies\WindowsNotepad', 'DisableAIFeatures', 1)]))

    c = 'Telemetry'
    A(regTw(c, 'Minimum diagnostic data', 'AllowTelemetry=0. On Home/Pro Windows treats it as "Required" (the floor); true zero is Enterprise/Education only.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\DataCollection', n, v) for n, v in
             (('AllowTelemetry', 0), ('LimitDiagnosticLogCollection', 1), ('DisableOneSettingsDownloads', 1), ('AllowDeviceNameInTelemetry', 0), ('DoNotShowFeedbackNotifications', 1))]))
    A(svcTw(c, 'Telemetry services', 'Connected User Experiences (DiagTrack) and WAP push routing.',
            [('DiagTrack', 'auto'), ('dmwappushservice', 'demand')]))
    A(taskTw(c, 'Telemetry scheduled tasks', 'Compatibility Appraiser, CEIP, disk diagnostics, feedback, error queue.',
             [r'\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser', r'\Microsoft\Windows\Application Experience\ProgramDataUpdater',
              r'\Microsoft\Windows\Customer Experience Improvement Program\Consolidator', r'\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip',
              r'\Microsoft\Windows\DiskDiagnostic\Microsoft-Windows-DiskDiagnosticDataCollector', r'\Microsoft\Windows\Feedback\Siuf\DmClient',
              r'\Microsoft\Windows\Feedback\Siuf\DmClientOnScenarioDownload', r'\Microsoft\Windows\Windows Error Reporting\QueueReporting',
              r'\Microsoft\Windows\Autochk\Proxy']))
    A(regTw(c, 'No advertising ID', 'Per-app advertising ID off (policy + user).',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\AdvertisingInfo', 'DisabledByGroupPolicy', 1),
             R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo', 'Enabled', 0)]))
    A(regTw(c, 'No activity history', 'Timeline / activity feed collection and upload off.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\System', n, 0) for n in ('EnableActivityFeed', 'PublishUserActivities', 'UploadUserActivities')]))
    A(regTw(c, 'No tailored experiences', 'No tips and ads based on your diagnostic data.',
            [R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\Privacy', 'TailoredExperiencesWithDiagnosticDataEnabled', 0),
             R(HKCU, r'Software\Policies\Microsoft\Windows\CloudContent', 'DisableTailoredExperiencesWithDiagnosticData', 1)]))
    A(regTw(c, 'No typing & inking collection', 'Implicit text and ink collection off.',
            [R(HKCU, r'Software\Microsoft\InputPersonalization', 'RestrictImplicitTextCollection', 1),
             R(HKCU, r'Software\Microsoft\InputPersonalization', 'RestrictImplicitInkCollection', 1),
             R(HKCU, r'Software\Microsoft\Personalization\Settings', 'AcceptedPrivacyPolicy', 0)]))
    A(regTw(c, 'No feedback requests', 'Windows never asks "how likely are you to recommend".',
            [R(HKCU, r'Software\Microsoft\Siuf\Rules', 'NumberOfSIUFInPeriod', 0)]))
    A(regTw(c, 'No CEIP / inventory', 'Customer Experience Improvement Program and app telemetry engine off.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\SQMClient\Windows', 'CEIPEnable', 0),
             R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\AppCompat', 'AITEnable', 0)]))
    A(regTw(c, 'No error reporting upload', 'Windows Error Reporting policy off.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Error Reporting', 'Disabled', 1)]))

    c = 'Ads & nags'
    cdm = ['ContentDeliveryAllowed', 'FeatureManagementEnabled', 'OemPreInstalledAppsEnabled', 'PreInstalledAppsEnabled', 'PreInstalledAppsEverEnabled',
           'SilentInstalledAppsEnabled', 'SoftLandingEnabled', 'SystemPaneSuggestionsEnabled', 'RotatingLockScreenEnabled', 'RotatingLockScreenOverlayEnabled',
           'SubscribedContentEnabled'] + [f'SubscribedContent-{i}Enabled' for i in (310093, 338387, 338388, 338389, 338393, 353694, 353696, 353698, 88000326)]
    A(regTw(c, 'Kill content delivery', 'Suggested apps, silent app installs, lock screen "fun facts", Settings suggestions.',
            [R(HKCU, CDM, n, 0) for n in cdm]))
    A(regTw(c, 'No consumer features', 'Policy against promoted apps and cloud content (fully honored on Enterprise/Education).',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\CloudContent', n, 1) for n in
             ('DisableWindowsConsumerFeatures', 'DisableSoftLanding', 'DisableCloudOptimizedContent', 'DisableConsumerAccountStateContent')]))
    A(regTw(c, 'No Spotlight wallpapers', 'Desktop Spotlight and "learn about this picture" off. Pick your own wallpaper after.',
            [R(HKCU, r'Software\Policies\Microsoft\Windows\CloudContent', n, 1) for n in
             ('DisableSpotlightCollectionOnDesktop', 'DisableWindowsSpotlightFeatures', 'DisableThirdPartySuggestions')]))
    A(regTw(c, 'No "finish setting up" screen', 'The post-update "let\'s finish setting up your device" nag.',
            [R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement', 'ScoobeSystemSettingEnabled', 0)]))
    A(regTw(c, 'No tip notifications', 'Suggested toast notifications off.',
            [R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\Notifications\Settings\Windows.SystemToast.Suggested', 'Enabled', 0)]))
    A(regTw(c, 'No Start recommendations', 'Recommended apps/tips and account nags in Start.',
            [R(HKCU, ADV, 'Start_IrisRecommendations', 0), R(HKCU, ADV, 'Start_AccountNotifications', 0)]))
    A(regTw(c, 'No sync provider ads', 'OneDrive / M365 ads inside File Explorer.',
            [R(HKCU, ADV, 'ShowSyncProviderNotifications', 0)]))

    c = 'Search'
    A(regTw(c, 'No Bing / web results', 'Start search stays local.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Search', 'DisableWebSearch', 1),
             R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Search', 'ConnectedSearchUseWeb', 0),
             R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Search', 'AllowCortana', 0),
             R(HKCU, r'Software\Policies\Microsoft\Windows\Explorer', 'DisableSearchBoxSuggestions', 1),
             R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\Search', 'BingSearchEnabled', 0)]))
    A(regTw(c, 'No search highlights', 'No doodles and trending stuff in the search box.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Search', 'EnableDynamicContentInWSB', 0),
             R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\SearchSettings', 'IsDynamicSearchBoxEnabled', 0)]))
    A(regTw(c, 'Search as icon', 'Taskbar search shrinks to an icon.',
            [R(HKCU, r'Software\Microsoft\Windows\CurrentVersion\Search', 'SearchboxTaskbarMode', 1)]))

    c = 'Shell 10-style'
    A(regTw(c, 'Start on the left', 'Taskbar icons aligned left.', [R(HKCU, ADV, 'TaskbarAl', 0)]))
    A(Tw(c, 'Classic context menu', 'Full right-click menu without "Show more options".',
         lambda: regGet(HKCU, CTXMENU + r'\InprocServer32', '') == '',
         lambda: regSet(HKCU, CTXMENU + r'\InprocServer32', '', SZ, ''),
         lambda: regDelTree(HKCU, CTXMENU),
         snap=lambda: {'key': regKeyExists(HKCU, CTXMENU), 'val': regSnap([(HKCU, CTXMENU + r'\InprocServer32', '')])},
         restore=lambda d: regRestore(d['val']) if d['key'] else regDelTree(HKCU, CTXMENU)))
    A(regTw(c, 'Show file extensions', 'Because .pdf.exe is a thing.', [R(HKCU, ADV, 'HideFileExt', 0, 1)]))
    A(regTw(c, 'Explorer opens This PC', 'Instead of Home with "recommended" files.', [R(HKCU, ADV, 'LaunchTo', 1)]))
    A(regTw(c, 'No Chat / Teams button', 'Taskbar chat icon off.',
            [R(HKCU, ADV, 'TaskbarMn', 0), R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\Windows Chat', 'ChatIcon', 3)]))

    c = 'Edge'
    A(regTw(c, 'Edge without junk', 'No Copilot sidebar, shopping, Rewards, first-run, recommendations, diag data.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Edge', n, v) for n, v in
             (('HubsSidebarEnabled', 0), ('HideFirstRunExperience', 1), ('EdgeShoppingAssistantEnabled', 0), ('PersonalizationReportingEnabled', 0),
              ('ShowMicrosoftRewards', 0), ('DiagnosticData', 0), ('ShowRecommendationsEnabled', 0))]))
    A(regTw(c, 'Edge not in background', 'No startup boost, no running after close.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Edge', 'StartupBoostEnabled', 0), R(HKLM, r'SOFTWARE\Policies\Microsoft\Edge', 'BackgroundModeEnabled', 0)]))

    c = 'Updates'
    wuItems = [(HKLM, WU, n) for n in ('DoNotConnectToWindowsUpdateInternetLocations', 'UpdateServiceUrlAlternate', 'WUServer', 'WUStatusServer', 'SetDisableUXWUAccess')] \
        + [(HKLM, WU + r'\AU', n) for n in ('UseWUServer', 'NoAutoUpdate', 'NoAutoRebootWithLoggedOnUsers')]
    A(regItemsTw(c, 'Block Windows Update (Store-safe)', 'OS updates go to a dead WSUS at 127.0.0.1, automatic updates and the "check online" link are off. Microsoft Store keeps working. Security patches stop: your call.',
                 wuBlockCheck, wuBlockOn, wuBlockOff, lambda: wuItems, risk=2))
    A(regTw(c, 'No driver updates via WU', 'Drivers never come from Windows Update.',
            [R(HKLM, WU, 'ExcludeWUDriversInQualityUpdate', 1), R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\DriverSearching', 'SearchOrderConfig', 0)]))
    A(svcTw(c, 'Update Orchestrator off', 'UsoSvc: schedules scans, downloads and reboots.', [('UsoSvc', 'delayed-auto')], risk=1))
    A(svcTw(c, 'Update Medic off', 'WaaSMedicSvc: the thing that "repairs" disabled update services.', [('WaaSMedicSvc', 'demand')], risk=1))
    A(regTw(c, 'No P2P update sharing', 'Delivery Optimization: HTTP only, no seeding to LAN/Internet.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization', 'DODownloadMode', 0)]))
    A(actionTw(c, 'Clean update download cache', 'Deletes SoftwareDistribution\\Download. Staged updates are gone.', wuCacheClean))

    c = 'Services'
    for name, svcs, rec, desc in [
        ('Xbox services', [('XblAuthManager', 'demand'), ('XblGameSave', 'demand'), ('XboxNetApiSvc', 'demand'), ('XboxGipSvc', 'demand')], True, 'Xbox Live auth, cloud saves, networking, accessories.'),
        ('Downloaded Maps Manager', [('MapsBroker', 'delayed-auto')], True, 'Offline maps.'),
        ('Retail Demo', [('RetailDemo', 'demand')], True, 'Store display mode.'),
        ('Wallet', [('WalletService', 'demand')], True, 'Wallet clients.'),
        ('Phone service', [('PhoneSvc', 'demand')], True, 'Telephony state.'),
        ('Fax', [('Fax', 'demand')], True, 'It is 2026.'),
        ('Error Reporting service', [('WerSvc', 'demand')], True, 'Crash report collection.'),
        ('Insider service', [('wisvc', 'demand')], True, 'Windows Insider Program.'),
        ('Search indexer', [('WSearch', 'delayed-auto')], False, 'File search gets slower, disk churn stops.'),
        ('SysMain (Superfetch)', [('SysMain', 'auto')], False, 'Mostly useless on NVMe.'),
    ]:
        A(svcTw(c, name, desc, svcs, rec=rec))
    A(regTw(c, 'No background UWP apps', 'Force-deny background for Store apps. Breaks background sync/notifications of MSIX apps.',
            [R(HKLM, r'SOFTWARE\Policies\Microsoft\Windows\AppPrivacy', 'LetAppsRunInBackground', 2)], rec=False, risk=1))

    c = 'Security'
    A(svcTw(c, 'Print Spooler off', 'No printer = no PrintNightmare.', [('Spooler', 'auto')]))
    A(svcTw(c, 'SMB server off', 'No file sharing FROM this PC. Accessing other shares still works.', [('LanmanServer', 'auto')]))
    A(regItemsTw(c, 'NetBIOS over TCP/IP off', 'All current adapters. New adapters get the default again.', netbiosCheck, netbiosSet(2), netbiosSet(0),
                 lambda: [(HKLM, NETBT + '\\' + i, 'NetbiosOptions') for i in regKeys(HKLM, NETBT)]))
    A(featTw(c, 'SMB1Protocol', 'SMB1 off', 'The protocol WannaCry loved.'))
    A(regTw(c, 'Remote Desktop off', 'Deny incoming RDP.', [R(HKLM, r'SYSTEM\CurrentControlSet\Control\Terminal Server', 'fDenyTSConnections', 1, 0)]))
    A(regTw(c, 'Remote Assistance off', 'No unsolicited help.', [R(HKLM, r'SYSTEM\CurrentControlSet\Control\Remote Assistance', 'fAllowToGetHelp', 0, 1)]))
    A(svcTw(c, 'WinRM off', 'Remote management.', [('WinRM', 'demand')]))
    A(Tw(c, 'Public network: block all inbound', 'Ignores allow-rules on Public networks (cafes, hotels). Private/Domain untouched.',
         lambda: None if P.get('fwPublic') is None else P.get('fwPublic') == 'False',
         lambda: psOk('Set-NetFirewallProfile -Profile Public -AllowInboundRules False'),
         lambda: psOk('Set-NetFirewallProfile -Profile Public -AllowInboundRules NotConfigured'), risk=1,
         snap=lambda: P.get('fwPublic'),
         restore=lambda d: psOk(f"Set-NetFirewallProfile -Profile Public -AllowInboundRules {d if d in ('True', 'False', 'NotConfigured') else 'NotConfigured'}")))

    c = 'Disk'
    A(Tw(c, 'Hibernation off', 'Deletes hiberfil.sys (about the size of your RAM).', hiberCheck,
         lambda: runOk(['powercfg.exe', '/h', 'off']), lambda: runOk(['powercfg.exe', '/h', 'on']),
         snap=lambda: hiberCheck() is False, restore=lambda d: runOk(['powercfg.exe', '/h', 'on']) if d else None))
    A(regTw(c, 'Fast startup off', 'Real shutdowns. Mandatory for dual boot.',
            [R(HKLM, r'SYSTEM\CurrentControlSet\Control\Session Manager\Power', 'HiberbootEnabled', 0, 1)]))
    A(Tw(c, 'Reserved storage off', 'Frees ~7 GB kept for updates.',
         lambda: None if P.get('reserved') is None else P.get('reserved') == 'disabled',
         lambda: runOk(['dism.exe', '/Online', '/Set-ReservedStorageState', '/State:Disabled', '/English']),
         lambda: runOk(['dism.exe', '/Online', '/Set-ReservedStorageState', '/State:Enabled', '/English']),
         snap=lambda: P.get('reserved'),
         restore=lambda d: runOk(['dism.exe', '/Online', '/Set-ReservedStorageState', '/State:Enabled', '/English']) if d == 'enabled' else None))
    A(actionTw(c, 'WinSxS cleanup + ResetBase', 'Several GB back. Installed updates become permanent. Takes minutes.',
               lambda: runOk(['dism.exe', '/Online', '/Cleanup-Image', '/StartComponentCleanup', '/ResetBase', '/English'], 3600), rec=False))

    for cap, name, rec in [('App.StepsRecorder', 'Steps Recorder', True), ('MathRecognizer', 'Math Recognizer', True),
                           ('Microsoft.Windows.PowerShell.ISE', 'PowerShell ISE', True), ('Browser.InternetExplorer', 'Internet Explorer mode', True),
                           ('Print.Fax.Scan', 'Fax and Scan', True), ('Media.WindowsMediaPlayer', 'Legacy Windows Media Player', True),
                           ('Microsoft.Windows.WordPad', 'WordPad', True), ('App.Support.QuickAssist', 'Quick Assist (legacy)', True),
                           ('Hello.Face', 'Windows Hello Face', False)]:
        A(capTw(cap, name, rec=rec))

    c = 'Misc'
    A(Tw(c, 'Remove OneDrive', 'Uninstalls the OneDrive client. Undo installs it again with winget (internet needed).',
         lambda: not P.get('onedrive', True), oneDriveOff,
         lambda: runOk(['winget', 'install', '--id', 'Microsoft.OneDrive', '-e', '--source', 'winget', '--accept-package-agreements',
                        '--accept-source-agreements', '--disable-interactivity', '--silent'], 1800), rec=False))
    A(regTw(c, 'Hardware clock in UTC', 'RealTimeIsUniversal=1 so Linux and Windows agree on time.',
            [R(HKLM, r'SYSTEM\CurrentControlSet\Control\TimeZoneInformation', 'RealTimeIsUniversal', 1)]))

    if MODE == 'persistent':
        c = 'Pienify!'
        A(Tw(c, '"pien" command', f'Adds {APPDIR} to your PATH so "pien" works from any terminal.', pathCheck, pathOn, pathOff))
        A(Tw(c, 'Start menu shortcut', 'Pienify! in Start.', lambda: os.path.exists(LNK), lnkOn, lnkOff))

    env = os.environ.get
    win, pf, pf86 = env('SystemRoot', r'C:\Windows'), env('ProgramFiles', r'C:\Program Files'), env('ProgramFiles(x86)', r'C:\Program Files (x86)')
    sys32 = os.path.join(win, 'System32')
    exe = {'Steps Recorder': os.path.join(sys32, 'psr.exe'), 'Math Recognizer': os.path.join(pf, r'Common Files\Microsoft Shared\Ink\mip.exe'),
           'PowerShell ISE': os.path.join(sys32, r'WindowsPowerShell\v1.0\powershell_ise.exe'), 'Internet Explorer mode': os.path.join(pf, r'Internet Explorer\iexplore.exe'),
           'Fax and Scan': os.path.join(sys32, 'WFS.exe'), 'Legacy Windows Media Player': os.path.join(pf, r'Windows Media Player\wmplayer.exe'),
           'WordPad': os.path.join(pf, r'Windows NT\Accessories\wordpad.exe'), 'Quick Assist (legacy)': os.path.join(sys32, 'quickassist.exe'),
           'Remove OneDrive': os.path.join(env('LOCALAPPDATA', ''), r'Microsoft\OneDrive\OneDrive.exe'),
           'Hardware clock in UTC': os.path.join(sys32, 'timedate.cpl'), 'Reserved storage off': os.path.join(sys32, 'cleanmgr.exe'),
           'WinSxS cleanup + ResetBase': os.path.join(sys32, 'cleanmgr.exe'), 'Hibernation off': os.path.join(sys32, 'powercfg.cpl'),
           'Fast startup off': os.path.join(sys32, 'powercfg.cpl'), 'Remote Desktop off': os.path.join(sys32, 'mstsc.exe'),
           'Print Spooler off': os.path.join(sys32, 'printui.exe'), 'Search indexer': os.path.join(sys32, 'SearchIndexer.exe')}
    for t in T:
        if t.name in exe:
            t.exe = exe[t.name]
        elif t.cat == 'Edge':
            t.exe = os.path.join(pf86, r'Microsoft\Edge\Application\msedge.exe')
        elif t.cat in ('Shell 10-style', 'Search'):
            t.exe = os.path.join(win, 'explorer.exe')
    return T


def doApply(t, want):
    if DRY:
        time.sleep(0.25)
        return 'dry run, nothing touched'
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
            notes.append(t.restore(data) or 'restored what you had before')
        else:
            notes.append(t.off() or ('reverted to Windows default' if t.snap else ''))
        journal.drop(t)
    return '; '.join(n for n in notes if n)

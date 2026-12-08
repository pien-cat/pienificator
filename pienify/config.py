import ctypes, json, os, sys


def argVal(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


HOME = argVal('--home', os.path.join(os.environ.get('APPDATA', ''), 'Pienify!'))


MODE = argVal('--mode', 'temp')


APPDIR = os.path.join(HOME, 'app')


CFG = os.path.join(HOME, 'config.json')


LNK = os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs\Pienify!.lnk')


ADMIN = bool(ctypes.windll.shell32.IsUserAnAdmin())


DRY = '--dry-run' in sys.argv


def readVersion():
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'VERSION'), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return '0.0.0'


VERSION = readVersion()


KEEP = r'Microsoft\.WindowsStore|Microsoft\.StorePurchaseApp|Microsoft\.DesktopAppInstaller|Microsoft\.VCLibs|Microsoft\.UI\.Xaml|Microsoft\.NET\.Native|Microsoft\.WindowsAppRuntime|Microsoft\.Services\.Store|XboxIdentityProvider'


def loadCfg():
    try:
        with open(CFG, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def saveCfg(c):
    os.makedirs(HOME, exist_ok=True)
    with open(CFG, 'w', encoding='utf-8') as f:
        json.dump(c, f, indent=2)

import ctypes, json, os, re, tempfile, threading, urllib.parse, urllib.request
from ctypes import wintypes
from .config import HOME, MODE
from .images import pngLoad, pngSave, slug
from .sysutil import P

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'icons')
USER = os.path.join(HOME, 'icons')
CACHE = os.path.join(HOME if MODE == 'persistent' else os.path.join(tempfile.gettempdir(), 'Pienify-cache'), 'cache', 'icons')
PFNS = os.path.join(CACHE, 'pfn.json')
KNOWN = (('Clipchamp.Clipchamp', 'yxz26nhyzhsrt'), ('MicrosoftWindows.', 'cw5n1h2txyewy'), ('MicrosoftCorporationII.', '8wekyb3d8bbwe'), ('Microsoft.', '8wekyb3d8bbwe'))
CATALOG = 'https://displaycatalog.mp.microsoft.com/v7.0/products/lookup?alternateId=PackageFamilyName&market=US&languages=en-us&fieldsTemplate=details&value='
VERSION = [0]
BUSY = [0]
_pending = set()
_lock = threading.Lock()


def pfnMap():
    try:
        with open(PFNS, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    changed = False
    for name, loc in (P.get('appxLoc') or {}).items():
        m = re.search(r'__([a-z0-9]{13})$', loc.rstrip('\\/'))
        if m and d.get(name) != f'{name}_{m.group(1)}':
            d[name] = f'{name}_{m.group(1)}'
            changed = True
    if changed:
        try:
            os.makedirs(CACHE, exist_ok=True)
            with open(PFNS, 'w', encoding='utf-8') as f:
                json.dump(d, f, indent=1, sort_keys=True)
        except OSError:
            pass
    return d


def guessPfn(pkg):
    for pre, h in KNOWN:
        if pkg.startswith(pre):
            return f'{pkg}_{h}'
    return None


def get(url, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Pienify'}), timeout=timeout) as r:
        return r.read()


def storeLogo(pfn, dst):
    data = json.loads(get(CATALOG + urllib.parse.quote(pfn)))
    for prod in data.get('Products') or []:
        for lp in prod.get('LocalizedProperties') or []:
            imgs = [i for i in lp.get('Images') or [] if i.get('ImagePurpose') in ('Logo', 'Tile') and i.get('Uri')]
            imgs.sort(key=lambda i: (i['ImagePurpose'] != 'Logo', abs((i.get('Width') or 0) - 48)))
            for i in imgs[:3]:
                uri = i['Uri']
                raw = get(('https:' + uri if uri.startswith('//') else uri) + '?w=48&h=48&format=png')
                tmp = dst + '.part'
                with open(tmp, 'wb') as f:
                    f.write(raw)
                try:
                    pngLoad(tmp)
                    os.replace(tmp, dst)
                    return True
                except Exception:
                    os.remove(tmp)
    return False


def fetchStore(t):
    if not t.pkg:
        return
    cp = os.path.join(CACHE, slug(t.name) + '.png')
    with _lock:
        if t.name in _pending or os.path.isfile(cp):
            return
        _pending.add(t.name)
        BUSY[0] += 1

    def work():
        try:
            pfn = pfnMap().get(t.pkg) or guessPfn(t.pkg)
            os.makedirs(CACHE, exist_ok=True)
            if pfn and storeLogo(pfn, cp):
                VERSION[0] += 1
        except Exception:
            pass
        finally:
            with _lock:
                BUSY[0] -= 1

    threading.Thread(target=work, daemon=True).start()


def loadFirst(paths):
    for p in paths:
        if os.path.isfile(p):
            try:
                return pngLoad(p)
            except Exception:
                pass
    return None


def catIcon(cat):
    s = slug(cat)
    return loadFirst([os.path.join(USER, s + '.png'), os.path.join(ASSETS, s + '.png')])


class ICONINFO(ctypes.Structure):
    _fields_ = [('fIcon', wintypes.BOOL), ('xHotspot', wintypes.DWORD), ('yHotspot', wintypes.DWORD),
                ('hbmMask', wintypes.HBITMAP), ('hbmColor', wintypes.HBITMAP)]


class BITMAP(ctypes.Structure):
    _fields_ = [('bmType', wintypes.LONG), ('bmWidth', wintypes.LONG), ('bmHeight', wintypes.LONG), ('bmWidthBytes', wintypes.LONG),
                ('bmPlanes', wintypes.WORD), ('bmBitsPixel', wintypes.WORD), ('bmBits', wintypes.LPVOID)]


class BMIH(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD), ('biSizeImage', wintypes.DWORD),
                ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD), ('pad', wintypes.DWORD * 4)]


def _api():
    sh, u, g = ctypes.windll.shell32, ctypes.windll.user32, ctypes.windll.gdi32
    sh.SHDefExtractIconW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.UINT, ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT]
    sh.SHDefExtractIconW.restype = ctypes.c_long
    u.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
    u.DestroyIcon.argtypes = [wintypes.HICON]
    u.GetDC.argtypes = [wintypes.HWND]
    u.GetDC.restype = wintypes.HDC
    u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    g.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID]
    g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(BMIH), wintypes.UINT]
    g.DeleteObject.argtypes = [wintypes.HANDLE]
    return sh, u, g


def _bits(g, hdc, hbm, w, h):
    bi = BMIH(biSize=40, biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32)
    buf = (ctypes.c_ubyte * (w * h * 4))()
    if not g.GetDIBits(hdc, hbm, 0, h, buf, ctypes.byref(bi), 0):
        return None
    return bytes(buf)


def exeIcon(path, size=48):
    if not path or not os.path.isfile(path):
        return None
    sh, u, g = _api()
    hi = wintypes.HICON()
    if sh.SHDefExtractIconW(path, 0, 0, ctypes.byref(hi), None, size) != 0 or not hi.value:
        return None
    ii = ICONINFO()
    try:
        if not u.GetIconInfo(hi, ctypes.byref(ii)) or not ii.hbmColor:
            return None
        bm = BITMAP()
        g.GetObjectW(ii.hbmColor, ctypes.sizeof(BITMAP), ctypes.byref(bm))
        w, h = bm.bmWidth, abs(bm.bmHeight)
        hdc = u.GetDC(None)
        try:
            col = _bits(g, hdc, ii.hbmColor, w, h)
            mask = _bits(g, hdc, ii.hbmMask, w, h) if ii.hbmMask else None
        finally:
            u.ReleaseDC(None, hdc)
        if not col:
            return None
        hasAlpha = any(col[i] for i in range(3, len(col), 4))
        px = []
        for i in range(0, len(col), 4):
            a = col[i + 3] if hasAlpha else (0 if mask and mask[i] else 255)
            px.append((col[i + 2], col[i + 1], col[i], a))
        return w, h, px
    finally:
        if ii.hbmColor:
            g.DeleteObject(ii.hbmColor)
        if ii.hbmMask:
            g.DeleteObject(ii.hbmMask)
        u.DestroyIcon(hi)


def _score(f):
    n = f.lower()
    m = re.search(r'targetsize-(\d+)', n) or re.search(r'scale-(\d+)', n)
    size = int(m.group(1)) if m else 44
    if 'scale-' in n:
        size = size * 44 // 100
    return ('contrast' in n, 'unplated' not in n, abs(size - 48))


def appxLogo(pkg):
    loc = (P.get('appxLoc') or {}).get(pkg)
    if not loc:
        return None
    try:
        with open(os.path.join(loc, 'AppxManifest.xml'), encoding='utf-8-sig', errors='replace') as f:
            text = f.read()
    except OSError:
        return None
    for rel in re.findall(r'Square44x44Logo="([^"]+)"', text) + re.findall(r'<Logo>([^<]+)</Logo>', text):
        d = os.path.join(loc, os.path.dirname(rel))
        stem = os.path.splitext(os.path.basename(rel))[0].lower()
        try:
            files = [f for f in os.listdir(d) if f.lower().startswith(stem) and f.lower().endswith('.png')]
        except OSError:
            continue
        for f in sorted(files, key=_score):
            try:
                return pngLoad(os.path.join(d, f))
            except Exception:
                continue
    return None


def extract(t):
    try:
        if t.pkg:
            return appxLogo(t.pkg)
        if t.exe:
            return exeIcon(t.exe)
    except Exception:
        return None
    return None


def realIcon(t):
    s = slug(t.name)
    own = loadFirst([os.path.join(USER, s + '.png')])
    if own:
        return own
    cp = os.path.join(CACHE, s + '.png')
    img = extract(t)
    if img:
        if not os.path.isfile(cp):
            try:
                os.makedirs(CACHE, exist_ok=True)
                pngSave(cp, img)
            except OSError:
                pass
        return img
    cached = loadFirst([cp])
    if cached:
        return cached
    bundled = t.icon and loadFirst([os.path.join(USER, t.icon + '.png'), os.path.join(ASSETS, t.icon + '.png')])
    if bundled:
        return bundled
    fetchStore(t)
    return None

import json, os, time, urllib.parse, urllib.request
from .config import HOME
from .sysutil import HKCU, HKLM, P, ps, regDel, regRaw, regSet, run

JPATH = os.path.join(HOME, 'journal.json')
HIVES = {'HKLM': HKLM, 'HKCU': HKCU}
HNAME = {HKLM: 'HKLM', HKCU: 'HKCU'}
RP = {'done': False}


def key(t):
    return f'{t.cat}/{t.name}'


def load():
    try:
        with open(JPATH, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def store(j):
    os.makedirs(HOME, exist_ok=True)
    tmp = JPATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=1)
    os.replace(tmp, JPATH)


def get(t):
    rec = load().get(key(t))
    return rec['data'] if rec else None


def put(t, data):
    j = load()
    if key(t) not in j:
        j[key(t)] = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'data': data}
        store(j)


def drop(t):
    j = load()
    if j.pop(key(t), None) is not None:
        store(j)


def enc(v):
    return {'hex': v.hex()} if isinstance(v, bytes) else v


def dec(v):
    return bytes.fromhex(v['hex']) if isinstance(v, dict) and 'hex' in v else v


def regSnap(items):
    out = []
    for h, p, n in items:
        r = regRaw(h, p, n)
        out.append([HNAME[h], p, n, None if r is None else [enc(r[0]), r[1]]])
    return out


def regRestore(snap):
    for hn, p, n, v in snap:
        if v is None:
            regDel(HIVES[hn], p, n)
        else:
            regSet(HIVES[hn], p, n, v[1], dec(v[0]))


def restorePoint():
    if RP['done']:
        return ''
    RP['done'] = True
    rc, o, e = ps("Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore' SystemRestorePointCreationFrequency 0 -Type DWord\n"
                  "Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction SilentlyContinue\n"
                  "Checkpoint-Computer -Description 'Pienify!' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop", 600)
    return 'restore point created' if rc == 0 else 'restore point failed: ' + ((e or o).strip().splitlines() or ['?'])[-1][:100]


def storeId(pfn):
    url = ('https://displaycatalog.mp.microsoft.com/v7.0/products/lookup?alternateId=PackageFamilyName&value='
           + urllib.parse.quote(pfn) + '&market=US&languages=en-US&fieldsTemplate=Details')
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            prods = json.load(r).get('Products') or []
        return prods[0].get('ProductId') if prods else None
    except (OSError, ValueError):
        return None


def pfnGuess(pkg):
    known = (P.get('appxPfn') or {}).get(pkg)
    if known:
        return [known]
    return [f'{pkg}_{pub}' for pub in ('8wekyb3d8bbwe', 'cw5n1h2txyewy')] if pkg.startswith('Microsoft') else []


def storeInstall(pfns):
    page = None
    for pfn in pfns:
        pid = storeId(pfn)
        if not pid:
            continue
        rc, o, e = run(['winget', 'install', '--source', 'msstore', '--id', pid, '--accept-package-agreements',
                        '--accept-source-agreements', '--disable-interactivity', '--silent'], 1800)
        out = (o + e).lower()
        if rc == 0 or 'already installed' in out:
            return f'reinstalled from Microsoft Store ({pid})'
        if 'no package found' in out:
            page = page or pid
            continue
        raise RuntimeError(((e or o).strip().splitlines() or [f'winget exit {rc}'])[-1][:160])
    if page:
        try:
            os.startfile(f'ms-windows-store://pdp/?ProductId={page}')
        except OSError:
            pass
        raise RuntimeError(f'winget does not offer it (Store id {page}), opened its Store page: install it there, then press R')
    raise RuntimeError('not in Microsoft Store, it stays removed')

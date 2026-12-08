import json, os, re, time
from .config import HOME
from .journal import load as journalLoad
from .lang import T, tpl

TDIR = os.path.join(HOME, 'templates')
VENDOR = ('Intel Arc Software', 'Realtek Audio Control', 'Synaptics Utilities', 'Dolby Access')
KEEPAPPS = ('Media Player', 'Sound Recorder', 'Clock', 'Sticky Notes', 'Windows Hello Face')
PRIVACY = ('Telemetry', 'Copilot & AI', 'Ads & nags', 'Search', 'Edge')
SHELL = ('Shell 10-style', 'Ads & nags', 'Search')


def tid(t):
    return f'{t.cat}/{t.name}'


def builtins(tws):
    rec = [t for t in tws if not t.action and t.rec]
    out = [
        ('Recommended', 'on', [tid(t) for t in rec]),
        ('Privacy', 'on', [tid(t) for t in rec if t.cat in PRIVACY]),
        ('Clean shell', 'on', [tid(t) for t in rec if t.cat in SHELL]),
        ('Gamer-safe', 'on', [tid(t) for t in rec if 'Xbox' not in t.name and t.cat != 'Updates']),
        ('Offline box', 'on', [tid(t) for t in tws if not t.action and t.name not in VENDOR + KEEPAPPS]),
        ('Undo Pienify', 'off', [k for k in journalLoad() if k in {tid(t) for t in tws}]),
    ]
    return [{'name': tpl(n).get('name', n), 'desc': tpl(n).get('desc', ''), k: v} for n, k, v in out]


def userList():
    out = []
    if not os.path.isdir(TDIR):
        return out
    for f in sorted(os.listdir(TDIR)):
        if not f.endswith('.json'):
            continue
        p = os.path.join(TDIR, f)
        try:
            with open(p, encoding='utf-8') as fh:
                d = json.load(fh)
            d.setdefault('name', f[:-5])
            d['file'] = p
            out.append(d)
        except (OSError, ValueError):
            pass
    return out


def save(name, on):
    os.makedirs(TDIR, exist_ok=True)
    fn = re.sub(r'[^\w\- ]', '_', name).strip()[:40] or 'template'
    p = os.path.join(TDIR, fn + '.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'name': name, 'desc': T('tpl.savedBy', date=time.strftime('%Y-%m-%d %H:%M')), 'on': on}, f, indent=2)
    return p


def plan(tpl, tws):
    byId = {tid(t): t for t in tws}
    q = {}
    for i in tpl.get('on', []):
        t = byId.get(i)
        if t and not t.action and t.state is False:
            q[t] = True
    for i in tpl.get('off', []):
        t = byId.get(i)
        if t and t.state is True and t.off is not None:
            q[t] = False
    return q

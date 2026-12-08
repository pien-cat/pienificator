import json, os, re, time
from .config import HOME
from .journal import load as journalLoad

TDIR = os.path.join(HOME, 'templates')
VENDOR = ('Intel Arc Software', 'Realtek Audio Control', 'Synaptics Utilities', 'Dolby Access')
KEEPAPPS = ('Media Player', 'Sound Recorder', 'Clock', 'Sticky Notes', 'Windows Hello Face')
PRIVACY = ('Telemetry', 'Copilot & AI', 'Ads & nags', 'Search', 'Edge')
SHELL = ('Shell 10-style', 'Ads & nags', 'Search')


def tid(t):
    return f'{t.cat}/{t.name}'


def builtins(tws):
    rec = [t for t in tws if not t.action and t.rec]
    return [
        {'name': 'Recommended', 'desc': 'Everything marked with * in the list. Sane default for any PC.',
         'on': [tid(t) for t in rec]},
        {'name': 'Privacy', 'desc': 'Telemetry, Copilot & AI, ads and nags, web search, Edge junk. Apps and system stay as they are.',
         'on': [tid(t) for t in rec if t.cat in PRIVACY]},
        {'name': 'Clean shell', 'desc': 'Windows 10 feel: Start on the left, classic context menu, no ads, no Bing in search.',
         'on': [tid(t) for t in rec if t.cat in SHELL]},
        {'name': 'Gamer-safe', 'desc': 'Recommended, but Xbox apps and services stay and Windows Update keeps working: anti-cheats and Game Pass want both.',
         'on': [tid(t) for t in rec if 'Xbox' not in t.name and t.cat != 'Updates']},
        {'name': 'Offline box', 'desc': 'Single-purpose machine that never needs patches (flashing tools, lab PCs): everything except vendor tools and a few harmless inbox apps.',
         'on': [tid(t) for t in tws if not t.action and t.name not in VENDOR + KEEPAPPS]},
        {'name': 'Undo Pienify', 'desc': 'Put back exactly what Pienify changed, from its journal: your old values, service modes, removed Store apps. Settings you made yourself before Pienify are not touched.',
         'off': [k for k in journalLoad() if k in {tid(t) for t in tws}]},
    ]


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
        json.dump({'name': name, 'desc': f"saved by Ame {time.strftime('%Y-%m-%d %H:%M')}", 'on': on}, f, indent=2)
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

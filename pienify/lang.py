import json, os
from .config import loadCfg

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'translations')


def load(code):
    try:
        with open(os.path.join(DIR, code + '.json'), encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CODE = os.environ.get('PIEN_LANG') or loadCfg().get('lang') or 'en'
EN = load('en')
CUR = EN if CODE == 'en' else load(CODE)


def get(sec, key):
    for d in (CUR, EN):
        v = d.get(sec, {}).get(key)
        if v is not None:
            return v
    return None


def T(key, **kw):
    v = get('ui', key)
    if v is None:
        return key
    if isinstance(v, list):
        return [x.format(**kw) for x in v] if kw else v
    return v.format(**kw) if kw else v


def tw(tid):
    return get('tweaks', tid) or {}


def cat(c):
    return get('cats', c) or c


def tpl(name):
    return get('templates', name) or {}

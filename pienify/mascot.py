import os, re, tempfile, threading, zlib
from .config import HOME, MODE
from .images import blocks, builtinCat, cover, fit, keyBg, pngLoad, shade, sixel, toPng


class Mascot:
    EXTS = ('png', 'webp', 'jpg', 'jpeg', 'gif', 'bmp')

    def __init__(s, name='mascot', fallback=None, label='built-in P-chan cat'):
        s.name, s.fallback = name, fallback or builtinCat
        s.src, s.path, s.err, s.cache, s.cell, s.credit = None, label, '', {}, (8, 16), []
        s.found = s.whole = False
        s.keyed, s.noBg, s.pixel = None, True, False
        s.lock, s.busy = threading.Lock(), set()
        for base in (HOME, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets')):
            p = next((q for q in (os.path.join(base, f'{name}.{e}') for e in s.EXTS) if os.path.isfile(q)), None)
            if p:
                s.path, s.found = p, True
                t = os.path.join(base, f'{name}.txt')
                if os.path.isfile(t):
                    with open(t, encoding='utf-8-sig') as f:
                        s.credit = [l.strip() for l in f if l.strip()]
                break

    def load(s):
        if s.src is not None:
            return
        if s.found:
            try:
                s.src = pngLoad(s.path if s.path.lower().endswith('.png') else s.converted(s.path))
            except Exception as e:
                s.err = f'{os.path.basename(s.path)}: {e}'
        if s.src is None:
            s.src = s.fallback()
        s.pixel = max(s.src[0], s.src[1]) <= 128

    def source(s):
        s.load()
        if not s.noBg:
            return s.src
        if s.keyed is None:
            s.keyed = keyBg(s.src) or False
        return s.keyed or s.src

    def converted(s, p):
        d = HOME if MODE == 'persistent' and os.path.isdir(HOME) else tempfile.gettempdir()
        tag = zlib.crc32(f'{os.path.abspath(p)}|{os.path.getmtime(p)}|{os.path.getsize(p)}'.encode()) & 0xffffffff
        out = os.path.join(d, f'.{s.name}~{tag:08x}.png')
        if not os.path.isfile(out):
            for e in os.scandir(d):
                if e.name.endswith('.png') and (e.name.startswith(f'.{s.name}~') or re.fullmatch(r'\.mascot-[0-9a-f]{8}\.png', e.name)):
                    try:
                        os.remove(e.path)
                    except OSError:
                        pass
            toPng(p, out)
        return out

    def make(s, mode, y, x, wc, hc, dim):
        cw, chh = s.cell if mode == 'sixel' else (1, 2)
        tw, th = wc * cw, hc * chh
        src = s.source()
        if s.whole and not s.pixel:
            k = min(tw / src[0], th / src[1])
            img = cover(src, max(1, int(src[0] * k)), max(1, int(src[1] * k)))
            ox = x + max(0, (wc - -(-img[0] // cw)) // 2)
            y += max(0, (hc - -(-img[1] // chh)) // 2)
        elif s.pixel:
            img = fit(src, tw, th)
            ox = x + max(0, (wc - (img[0] + cw - 1) // cw) // 2)
        else:
            img, ox = cover(src, tw, th), x
        if dim:
            img = shade(img)
        return (f'\x1b[{y + 1};{ox + 1}H' + sixel(img)) if mode == 'sixel' else blocks(img, y + 1, ox + 1)

    def render(s, mode, y, x, wc, hc, dim=False):
        key = (mode, y, x, wc, hc, s.noBg, dim)
        if key not in s.cache:
            with s.lock:
                if key not in s.cache:
                    s.cache[key] = s.make(mode, y, x, wc, hc, dim)
        return s.cache[key]

    def later(s, mode, y, x, wc, hc, dim=False):
        key = (mode, y, x, wc, hc, s.noBg, dim)
        if key in s.cache:
            return s.cache[key]
        if key not in s.busy:
            s.busy.add(key)

            def run():
                try:
                    s.render(mode, y, x, wc, hc, dim)
                except Exception as e:
                    s.cache[key], s.err = '', str(e)
                finally:
                    s.busy.discard(key)

            threading.Thread(target=run, daemon=True).start()
        return None

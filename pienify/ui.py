import ctypes, curses, os, re, shutil, subprocess, tempfile, textwrap, threading, time
from ctypes import wintypes
from .config import ADMIN, DRY, HOME, MODE, VERSION, loadCfg, saveCfg
from . import icons, lang
from .icons import catIcon, pfnMap, realIcon
from .images import blocks, cover, fit, onBg, pngLoad, scaleNearest, shade, sixel
from .lang import T, cat as catName
from .mascot import Mascot
from .sysutil import HKLM, LIVE, probe, regGet
from .term import applyPalette, conWrite, isGo, mascotMode, maximize, winState
from .templates import builtins, plan, save, tid, userList
from .tweaks import NA, R, doApply


GAUGES = ['gauge.bloat', 'gauge.spying', 'gauge.nags']


FACES = ['(^_^)', '(^_^)', '(o_o)', '(-_-;)', '(;_;)', 'pien (;_;)']


TB = 3


MENUICONS = ['apply', 'queue', 'templates', 'logs', 'recommend', 'selectall', 'clear', 'rescan', 'language', 'help', 'credits', 'quit']


TABS = [('menu', '≡ ', None), ('tweaks', '', 'tweaks'), ('about', '♥ ', 'stats'), ('logs', '', 'chat'), ('help', '? ', None)]


FLAGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'flags')


SPIN = '|/-\\'


DESK = '  .     *       .            +      .   '
LINK = re.compile(r'https?://[^\s)]+|github\.com/[\w.-]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
MDLINK = re.compile(r'\[([^\]]+)\]\(([^)]+)\)')


def sysLines():
    cv = r'SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    b = int(regGet(HKLM, cv, 'CurrentBuild') or 0)

    class MS(ctypes.Structure):
        _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD)] + [(n, ctypes.c_ulonglong) for n in
                    ('tp', 'ap', 'tpf', 'apf', 'tv', 'av', 'aev')]

    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    drv = os.environ.get('SystemDrive', 'C:')
    du = shutil.disk_usage(drv + '\\')
    return [f"{'Windows 11' if b >= 22000 else 'Windows 10'} {regGet(HKLM, cv, 'EditionID')} {regGet(HKLM, cv, 'DisplayVersion')}",
            T('sys.build', build=f"{b}.{regGet(HKLM, cv, 'UBR')}"),
            T('sys.disk', drv=drv, free=f'{du.free / 2**30:.0f}', total=f'{du.total / 2**30:.0f}', ram=f'{m.tp / 2**30:.0f}')]


class UI:
    WINS = ['tweaks', 'stats', 'chat']
    TITLES = {n: T('title.' + n) for n in WINS}
    FOOTS = {n: T('foot.' + n) for n in WINS}

    def __init__(s, scr, tws, mascot, work):
        s.scr, s.tws, s.mascot, s.work = scr, tws, mascot, work
        s.sys = sysLines()
        s.mmode = 'auto'
        s.mrect = None
        s.cats, s.catSec = [], {}
        for t in tws:
            if t.cat not in s.cats:
                s.cats.append(t.cat)
                s.catSec[t.cat] = t.section
        s.cleanCats = [c for c in s.cats if s.catSec[c] == 'cleaning']
        s.ci = s.ti = s.top = s.ctop = s.pane = s.chatOff = 0
        s.focus = 'tweaks'
        s.small = s.icons = False
        s.sprites, s.iconCache, s.realCache = [], {}, {}
        s.iconVer = 0
        s.pend = {}
        s.chat = []
        s.chatH = 5
        curses.curs_set(0)
        scr.keypad(True)
        s.colors()
        applyPalette()
        s.burst = 4
        s.dlgClr = s.dimRect = None
        s.guide = Mascot('guide')
        s.guide.whole, s.guide.noBg, s.guide.cell = True, False, mascot.cell
        s.tmoV = 3000
        s.artT = 0
        s.hit, s.dhit, s.lastClick = [], [], (0, None)
        try:
            curses.mousemask(curses.ALL_MOUSE_EVENTS)
            curses.mouseinterval(0)
        except curses.error:
            pass
        s.greet()

    def greet(s):
        s.say('P-chan', T('say.hi'))
        if DRY:
            s.say('P-chan', T('say.dry'), 'pend')

    def zone(s, y, x, h, w, *act):
        s.hit.append((y, x, h, w, act))

    @staticmethod
    def hitAt(zones, my, mx):
        for y, x, h, w, act in reversed(zones):
            if y <= my < y + h and x <= mx < x + w:
                return act
        return None

    @staticmethod
    def mouseEv():
        try:
            _, mx, my, _, b = curses.getmouse()
            return mx, my, b
        except curses.error:
            return None

    def dblClick(s, key):
        now = time.time()
        d = s.lastClick[1] == key and now - s.lastClick[0] < 0.4
        s.lastClick = (0, None) if d else (now, key)
        return d

    def mouse(s):
        ev = s.mouseEv()
        if not ev:
            return None
        mx, my, b = ev
        act = s.hitAt(s.hit, my, mx)
        if not act:
            return None
        wheel = -1 if b & curses.BUTTON4_PRESSED else (1 if b & curses.BUTTON5_PRESSED else 0)
        its = s.items()
        if wheel:
            if act[0] in ('cat', 'catlist'):
                s.ci = max(0, min(len(s.cats) - 1, s.ci + wheel))
                s.ti = s.top = 0
            elif act[0] in ('item', 'check', 'itemlist'):
                s.ti = max(0, min(len(its) - 1, s.ti + 3 * wheel))
            elif act[0] == 'chat':
                s.chatOff = max(0, s.chatOff - 2 * wheel)
            return None
        if b & curses.BUTTON3_PRESSED and act[0] in ('item', 'check'):
            s.focus, s.pane, s.ti = 'tweaks', 1, act[1]
            s.details(its[act[1]])
            return None
        if not b & curses.BUTTON1_PRESSED:
            return None
        a0 = act[0]
        if a0 == 'cat':
            s.focus, s.pane, s.ci, s.ti, s.top = 'tweaks', 0, act[1], 0, 0
        elif a0 in ('item', 'check'):
            s.focus, s.pane, s.ti = 'tweaks', 1, act[1]
            if a0 == 'check' or s.dblClick(('item', s.ci, act[1])):
                s.toggle(its[act[1]])
        elif a0 == 'tab':
            key, win = act[1], next(w for k, _, w in TABS if k == act[1])
            if key == 'menu':
                return s.startMenu()
            if key == 'help':
                s.help()
            elif s.small:
                s.focus = win
            elif key == 'about':
                s.credits()
            elif key == 'logs':
                s.chatView()
            elif s.queueView() == 'go':
                return 'go'
        elif a0 == 'close' and act[1] == 'tweaks':
            return 'quit'
        elif a0 == 'go':
            return 'go'
        elif a0 == 'pet':
            pets = T('pet')
            s.say('P-chan', pets[int(time.time()) % len(pets)])
        return None

    def startMenu(s):
        acts = list(zip(T('menu'), [s.apply, lambda: s.queueView() == 'go' and s.apply(), s.templates, s.chatView, lambda: s.recommend(s.cleanCats),
                                    lambda: s.selectAll(s.cleanCats), lambda: (s.pend.clear(), s.say('P-chan', T('say.queueCleared'))),
                                    s.rescan, s.pickLang, s.help, s.credits, None]))
        sel = 0
        s.tmo(3000)
        while True:
            H, W = s.scr.getmaxyx()
            h = len(acts) + 4
            pad = '    ' if s.icons else ''
            s.dialog([f' {pad}{n}' for n, _ in acts], T('menu.title'), (), hl=sel, at=(max(1, H - TB - h - 1), 0), lineZones=True, icons=MENUICONS)
            k = s.key()
            pick = None
            if k == curses.KEY_MOUSE:
                ev = s.mouseEv()
                if ev:
                    act = s.hitAt(s.dhit, ev[1], ev[0])
                    if ev[2] & curses.BUTTON1_PRESSED:
                        if not act:
                            return None
                        pick = act[1]
                    elif act and ev[2] & (curses.BUTTON4_PRESSED | curses.BUTTON5_PRESSED):
                        sel = (sel + (-1 if ev[2] & curses.BUTTON4_PRESSED else 1)) % len(acts)
            elif k in (curses.KEY_UP, 'k'):
                sel = (sel - 1) % len(acts)
            elif k in (curses.KEY_DOWN, 'j'):
                sel = (sel + 1) % len(acts)
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                pick = sel
            elif k in ('\x1b', 'q', 'Q'):
                return None
            if pick is not None:
                fn = acts[pick][1]
                if fn is None:
                    return 'quit'
                fn()
                return None

    def colors(s):
        s.c = {}
        if not curses.has_colors():
            return
        curses.start_color()
        bg = curses.COLOR_BLACK
        try:
            curses.use_default_colors()
            bg = -1
        except curses.error:
            pass
        hi = 8 if curses.COLORS >= 16 else 0
        K, R, G, Y, B, M, C, Wt = (curses.COLOR_BLACK, curses.COLOR_RED, curses.COLOR_GREEN, curses.COLOR_YELLOW,
                                   curses.COLOR_BLUE, curses.COLOR_MAGENTA, curses.COLOR_CYAN, curses.COLOR_WHITE)
        spec = {'pink': (M + hi, bg), 'cyan': (C + hi, bg), 'on': (G + hi, bg), 'pend': (Y + hi, bg), 'bad': (R + hi, bg),
                'dim': (K + hi, bg), 'text': (Wt, bg), 'desk': (M, K + hi), 'shadow': (K, K + hi), 'lite': (M + hi, bg), 'dark': (B, bg),
                'tAct': (K, M + hi), 'tIn': (Wt, K + hi), 'task': (K, M), 'taskAct': (K, Wt + hi), 'clock': (K, M + hi),
                'btn': (Wt + hi, K + hi), 'btnAct': (K, C + hi), 'sel': (K, M + hi), 'empty': (Wt, K + hi), 'go': (K, G + hi), 'veil': (B + hi if hi else B, K)}
        if hi:
            for n, col in (('on', G), ('pend', Y), ('bad', R)):
                spec['fill_' + n] = (K, col + hi)
                spec['part_' + n] = (col + hi, K + hi)
        for i, (n, (f, b)) in enumerate(spec.items(), 1):
            curses.init_pair(i, f, b)
            s.c[n] = curses.color_pair(i)

    def a(s, k):
        if k in s.c:
            return s.c[k]
        return curses.A_REVERSE if k in ('tAct', 'task', 'sel', 'btnAct', 'clock', 'taskAct', 'go') else (curses.A_BOLD if k in ('pink', 'cyan', 'on', 'pend', 'bad') else 0)

    def put(s, y, x, txt, attr=0, w=None):
        H, W = s.scr.getmaxyx()
        if y < 0 or y >= H or x < 0 or x >= W:
            return
        w = W - x if w is None else min(w, W - x)
        if y == H - 1:
            w = min(w, W - x - 1)
        if w <= 0:
            return
        try:
            s.scr.addnstr(y, x, txt, w, attr)
        except curses.error:
            pass

    def say(s, who, text, k='text'):
        s.chat.append((who, text, k))
        del s.chat[:-300]
        s.chatOff = 0

    def items(s):
        return [t for t in s.tws if t.cat == s.cats[s.ci]]

    def mark(s, t):
        if t in s.pend:
            return ('+' if s.pend[t] else '-'), s.a('pend')
        if t.action:
            return '>', s.a('cyan')
        if t.state is True:
            return 'x', s.a('on')
        if t.state is False:
            return ' ', 0
        if t.state == NA:
            return '~', s.a('dim')
        return '?', s.a('bad')

    def gauge(s, tag):
        ts = [t for t in s.tws if tag in t.tags and not t.action and t.state in (True, False) and t.rec]
        return 0 if not ts else round(100 * sum(1 for t in ts if t.state is False) / len(ts))

    def gauges(s):
        return [(n, s.gauge(n.replace('.', ':'))) for n in GAUGES]

    def bar(s, y, x, v, w, col):
        if 'fill_' + col not in s.c:
            n = v * (w - 2) // 100
            s.put(y, x, '[' + '#' * n + '.' * (w - 2 - n) + ']', s.a(col), w)
            return
        full, part = divmod(v * w * 8 // 100, 8)
        for i in range(w):
            if i < full:
                s.put(y, x + i, ' ', s.c['fill_' + col])
            elif i == full and part:
                s.put(y, x + i, ' ▏▎▍▌▋▊▉'[part], s.c['part_' + col])
            else:
                s.put(y, x + i, ' ', s.c['empty'])

    def frame(s, y, x, h, w, title, active, foot=''):
        sh = s.a('shadow')
        for r in range(y + 1, y + h + 1):
            s.put(r, x + w, '▒', sh)
        s.put(y + h, x + 1, '▒' * w, sh)
        for r in range(y, y + h):
            s.put(r, x, ' ' * w, s.a('text'))
        tb = s.a('tAct' if active else 'tIn')
        s.put(y, x, (' ' + title)[:w - 10].ljust(w - 10) + '[_][□][x]', tb, w)
        lite, dark = s.a('lite'), s.a('dark')
        for r in range(y + 1, y + h - 1):
            s.put(r, x, '│', lite)
            s.put(r, x + w - 1, '│', dark)
        s.put(y + h - 1, x, '└', lite)
        s.put(y + h - 1, x + 1, '─' * (w - 2), dark)
        s.put(y + h - 1, x + w - 1, '┘', dark)
        if foot and w > 12:
            s.put(y + h - 1, x + 2, f' {foot} '[:w - 4], s.a('dim'))
        return y + 1, x + 1, h - 2, w - 2

    def layout(s, H, W):
        s.small = not (W >= 100 and H >= 22 + TB)
        wh = H - 2 - TB
        if not s.small:
            sw = 34
            tw = W - sw - 5
            hs = min(max(13, wh * 3 // 4), wh - 6)
            return {'tweaks': (1, 1, wh, tw), 'stats': (1, tw + 3, hs, sw), 'chat': (hs + 2, tw + 3, wh - 1 - hs, sw)}
        return {s.focus: (1, 1, wh, W - 3)}

    def drawTweaks(s, iy, ix, ih, iw):
        dh = 5
        lh = ih - dh - 1
        lw = min(24, max(18, iw // 3))
        dark = s.a('dark')
        for r in range(lh):
            s.put(iy + r, ix + lw, '│', dark)
        s.put(iy + lh, ix, '─' * lw + '┴' + '─' * (iw - lw - 1), dark)
        s.zone(iy, ix, lh, lw, 'catlist')
        s.zone(iy, ix + lw + 1, lh, iw - lw - 1, 'itemlist')
        foc = s.focus == 'tweaks'
        rows, prev = [], None
        for i, c in enumerate(s.cats):
            if s.catSec[c] != prev:
                prev = s.catSec[c]
                rows.append(('hdr', prev))
            rows.append(('cat', i))
        ri = rows.index(('cat', s.ci))
        if ri - 1 < s.ctop:
            s.ctop = max(0, ri - 1 if rows[ri - 1][0] == 'hdr' else ri)
        if ri >= s.ctop + lh:
            s.ctop = ri - lh + 1
        for r in range(lh):
            if s.ctop + r >= len(rows):
                break
            kind, i = rows[s.ctop + r]
            if kind == 'hdr':
                s.put(iy + r, ix, f" == {T('sec.' + i)} ==".ljust(lw), s.a('pink') | curses.A_BOLD, lw)
                continue
            cat = s.cats[i]
            ts = [t for t in s.tws if t.cat == cat]
            done = sum(1 for t in ts if t.state is True)
            npend = sum(1 for t in ts if t in s.pend)
            right = (f'+{npend} ' if npend else '') + f'{done}/{len(ts)}'
            ox = 3 if s.icons else 0
            label = f' {catName(cat)}'[:lw - ox - len(right) - 2].ljust(lw - ox - len(right) - 1) + right
            attr = s.a('sel') if i == s.ci and foc and s.pane == 0 else (s.a('pink') if i == s.ci else s.a('text'))
            s.put(iy + r, ix + ox, label.ljust(lw - ox), attr, lw - ox)
            if s.icons:
                s.sprites.append((iy + r, ix + 1, 2, 1, ('cat', cat)))
            s.zone(iy + r, ix, 1, lw, 'cat', i)
        its = s.items()
        s.ti = max(0, min(s.ti, len(its) - 1))
        if s.ti < s.top:
            s.top = s.ti
        if s.ti >= s.top + lh:
            s.top = s.ti - lh + 1
        rx, rw = ix + lw + 1, iw - lw - 1
        for r in range(lh):
            i = s.top + r
            if i >= len(its):
                break
            t = its[i]
            g, ga = s.mark(t)
            tags = ('R' if t.reboot else ' ') + ('!' if t.off is None and not t.action else ' ') + ('*' if t.rec else ' ')
            sel = i == s.ti and foc and s.pane == 1
            base = s.a('sel') if sel else (s.a('text') if t.rec else s.a('dim'))
            s.put(iy + r, rx, ' [', base, rw)
            s.put(iy + r, rx + 2, g, base if sel else ga)
            s.put(iy + r, rx + 3, ('] ' + t.label)[:rw - 7].ljust(rw - 7) + tags + ' ', base, rw - 3)
            s.zone(iy + r, rx, 1, rw, 'item', i)
            s.zone(iy + r, rx, 1, 4, 'check', i)
        bw, bh = 16, 3
        dx = 8 if s.icons else 0
        tw = iw - bw - 5 - dx
        if its:
            t = its[s.ti]
            y = iy + lh + 1
            st = T('state.action') if t.action else T({True: 'state.on', False: 'state.off', NA: 'state.na'}.get(t.state, 'state.unknown'))
            flags = [st, T('risk')[t.risk], T('flag.rec' if t.rec else 'flag.opt')]
            if t.reboot:
                flags.append(T('flag.reboot'))
            if t.off is None and not t.action:
                flags.append(T('flag.oneway'))
            if s.icons:
                s.sprites.append((y + 1, ix + 1, 6, 3, ('big', t)))
            s.put(y, ix + 1 + dx, t.label, s.a('cyan'), tw)
            s.put(y, ix + len(t.label) + 3 + dx, '| ' + ' | '.join(flags), s.a('dim'), max(0, tw - len(t.label) - 3))
            for j, line in enumerate(textwrap.wrap(t.desc, tw)[:dh - 1]):
                s.put(y + 1 + j, ix + 1 + dx, line, s.a('text'))
        s.goButton(iy + lh + 1 + max(0, (dh - bh) // 2), ix + iw - bw - 2, bw, bh)

    def goButton(s, y, x, w, h):
        n = len(s.pend)
        att = s.a('go' if n else 'btn')
        sh = s.a('shadow')
        for r in range(h):
            s.put(y + r, x, ' ' * w, att)
            s.put(y + r + 1, x + w, '▒', sh)
        s.put(y + h, x + 1, '▒' * w, sh)
        s.put(y + h // 2, x, T('go.label').center(w), att | curses.A_BOLD)
        s.put(y + h - 1, x, (T('go.queued', n=n) if n else T('go.empty')).center(w), att)
        s.zone(y, x, h, w, 'go')

    def drawStats(s, iy, ix, ih, iw):
        for i, l in enumerate(s.sys):
            s.put(iy + i, ix + 1, l, s.a('dim'), iw - 2)
        g = s.gauges()
        y = iy + len(s.sys) + 1
        bw = max(4, iw - 14)
        for n, v in g:
            col = 'on' if v < 25 else ('pend' if v < 60 else 'bad')
            s.put(y, ix + 1, f'{T(n):<7}'[:7], s.a('pink'))
            s.bar(y, ix + 8, v, bw, col)
            s.put(y, ix + 9 + bw, f'{v:3d}%', s.a(col))
            y += 1
        mood = FACES[min(len(FACES) - 1, sum(v for _, v in g) // 50)]
        s.put(iy + ih - 1, ix + max(0, (iw - len(mood)) // 2), mood, s.a('pink'))
        mh = iy + ih - 2 - (y + 1)
        s.mrect = (y + 1, ix + 1, iw - 2, mh) if mh >= 3 and mascotMode(s.mmode) != 'off' else None
        if s.mrect:
            s.zone(y + 1, ix + 1, mh, iw - 2, 'pet')

    def chatLines(s, iw):
        out = []
        for who, text, k in s.chat:
            pre = f'{who}> '
            for j, l in enumerate(textwrap.wrap(text, max(8, iw - len(pre) - 2)) or ['']):
                out.append((pre if j == 0 else '', ' ' * len(pre) if j else '', l, k, who))
        return out

    def renderChat(s, iy, ix, ih, iw, off):
        lines = s.chatLines(iw)
        off = max(0, min(off, len(lines) - ih))
        end = len(lines) - off
        for r, (pre, pad, l, k, who) in enumerate(lines[max(0, end - ih):end]):
            if pre:
                s.put(iy + r, ix + 1, pre, s.a('cyan' if who == 'Ame' else 'pink'))
            s.put(iy + r, ix + 1 + len(pre or pad), l, s.a(k), iw - 2 - len(pre or pad))
        if off:
            s.put(iy, ix + iw - 4, '^^^', s.a('dim'))
        return off, len(lines)

    def drawChat(s, iy, ix, ih, iw):
        s.chatH = ih
        s.zone(iy, ix, ih, iw, 'chat')
        s.chatOff, _ = s.renderChat(iy, ix, ih, iw, s.chatOff)

    def veil(s):
        H, W = s.scr.getmaxyx()
        a = s.c.get('veil', curses.A_DIM)
        for y in range(H):
            try:
                s.scr.chgat(y, 0, W - (y == H - 1), a)
            except curses.error:
                pass

    def modal(s, y, x, h, w):
        s.veil()
        s.dimRect = (y, x, h + 1, w + 1)
        if s.dlgClr != ('veil', y, x, h, w):
            s.dlgClr = ('veil', y, x, h, w)
            s.scr.clearok(True)

    def bigBox(s, title, foot, wmax=110):
        s.draw(paint=False, flush=False)
        s.dhit = []
        H, W = s.scr.getmaxyx()
        w, h = min(W - 4, wmax), max(10, H - 4 - TB)
        y0, x0 = 2, (W - w) // 2
        s.modal(y0, x0, h, w)
        s.dhit.append((y0, x0, h, w, ('dialog',)))
        return (y0, x0, h, w), s.frame(y0, x0, h, w, title, True, foot)

    def chatView(s):
        off = 0
        s.tmo(3000)
        while True:
            rect, (iy, ix, ih, iw) = s.bigBox(T('chat.title'), T('chat.foot'))
            off, total = s.renderChat(iy, ix, ih, iw, off)
            s.flip()
            k = s.key()
            if k == curses.KEY_MOUSE:
                ev = s.mouseEv()
                if ev and ev[2] & curses.BUTTON4_PRESSED:
                    off += 3
                elif ev and ev[2] & curses.BUTTON5_PRESSED:
                    off -= 3
                elif ev and ev[2] & curses.BUTTON1_PRESSED and not s.hitAt(s.dhit, ev[1], ev[0]):
                    return
            elif k in (curses.KEY_UP, 'k', 'л'):
                off += 1
            elif k in (curses.KEY_DOWN, 'j', 'о'):
                off -= 1
            elif k == curses.KEY_PPAGE:
                off += ih
            elif k == curses.KEY_NPAGE:
                off -= ih
            elif k == curses.KEY_HOME:
                off = total
            elif k == curses.KEY_END:
                off = 0
            elif k in ('\x1b', 'q', 'Q', 'й', 'Й', '\n', '\r', curses.KEY_ENTER):
                return
            off = max(0, off)

    def queueView(s):
        sel = top = 0
        s.tmo(3000)
        while True:
            items = sorted(s.pend.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
            if not items:
                s.say('P-chan', T('queue.empty'))
                return None
            sel = max(0, min(sel, len(items) - 1))
            rect, (iy, ix, ih, iw) = s.bigBox(T('queue.title', n=len(items)), T('queue.foot'))
            rows = ih - 4
            top = max(0, min(top, sel, len(items) - rows))
            if sel >= top + rows:
                top = sel - rows + 1
            nOn = sum(1 for _, w in items if w)
            s.put(iy, ix + 2, T('count.apply', n=nOn), s.a('on'))
            s.put(iy, ix + 18, T('count.revert', n=len(items) - nOn), s.a('bad' if len(items) - nOn else 'dim'))
            for r in range(rows):
                i = top + r
                if i >= len(items):
                    break
                t, w = items[i]
                line = f" {'+' if w else '-'} {t.label}".ljust(iw - 26) + f'[{catName(t.cat)}]'
                s.put(iy + 2 + r, ix + 1, line[:iw - 2].ljust(iw - 2), s.a('sel') if i == sel else s.a('on' if w else 'bad'))
                s.dhit.append((iy + 2 + r, ix + 1, 1, iw - 2, ('line', i)))
            labs = T('queue.btns')
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                s.put(iy + ih - 1, bx, l, s.a('btnAct' if i == 2 else 'btn'))
                s.dhit.append((iy + ih - 1, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.flip()
            k = s.key()
            act = None
            if k == curses.KEY_MOUSE:
                ev = s.mouseEv()
                hit = s.hitAt(s.dhit, ev[1], ev[0]) if ev else None
                if ev and ev[2] & curses.BUTTON4_PRESSED:
                    sel -= 3
                elif ev and ev[2] & curses.BUTTON5_PRESSED:
                    sel += 3
                elif ev and ev[2] & curses.BUTTON1_PRESSED:
                    if not hit:
                        return None
                    if hit[0] == 'line':
                        act = 'del' if hit[1] == sel and s.dblClick(('q', sel)) else None
                        sel = hit[1]
                    elif hit[0] == 'btn':
                        act = ['del', 'clear', 'go', 'close'][hit[1]]
            elif k in (curses.KEY_UP, 'k', 'л'):
                sel -= 1
            elif k in (curses.KEY_DOWN, 'j', 'о'):
                sel += 1
            elif k == curses.KEY_PPAGE:
                sel -= rows
            elif k == curses.KEY_NPAGE:
                sel += rows
            elif k in (' ', curses.KEY_DC, '\x08', curses.KEY_BACKSPACE):
                act = 'del'
            elif k in ('c', 'C', 'с', 'С'):
                act = 'clear'
            elif isGo(k):
                act = 'go'
            elif k in ('\x1b', 'q', 'Q', 'й', 'Й'):
                act = 'close'
            if act == 'close':
                return None
            if act == 'go':
                return 'go'
            if act == 'clear':
                s.pend.clear()
                s.say('P-chan', T('say.queueCleared'))
                return None
            if act == 'del':
                t = items[sel][0]
                s.pend.pop(t, None)
                s.say('P-chan', T('say.unqueued', name=t.label))

    def drawTask(s, H, W):
        y0, y = H - TB, H - TB + TB // 2
        for r in range(y0, H):
            s.put(r, 0, ' ' * W, s.a('task'))
        x = 0
        for key, ic, win in TABS:
            if key == 'menu' and s.icons:
                ic = '   '
                s.sprites.append((y, x + 1, 2, 1, ('cat', 'start')))
            tab = f" {ic}{T('tab.' + key)} "
            att = s.a('clock') | curses.A_BOLD if key == 'menu' else s.a('taskAct' if win and win == s.focus else 'task')
            for r in range(y0, H):
                s.put(r, x, ' ' * len(tab), att)
            s.put(y, x, tab, att)
            s.zone(y0, x, TB, len(tab), 'tab', key)
            x += len(tab) + 1
        if s.pend:
            s.put(y, x + 1, f" {T('go.queued', n=len(s.pend))} ", s.a('clock'))
        right = f" {T('task.admin' if ADMIN else 'task.ro')} | {MODE} | {time.strftime('%H:%M')} "
        s.put(y, max(x, W - len(right) - 1), right, s.a('clock'))
        if DRY:
            s.put(y, max(x, W - len(right) - 12), f" {T('dry')} ", s.a('fill_bad') or curses.A_REVERSE)

    def draw(s, paint=True, flush=True):
        sc = s.scr
        sc.erase()
        s.hit, s.sprites = [], []
        s.dimRect = None
        s.icons = mascotMode(s.mmode) == 'sixel'
        H, W = sc.getmaxyx()
        if H < 15 + TB or W < 60:
            s.put(0, 0, T('small'), s.a('pink'))
            sc.refresh()
            return
        for y in range(H - TB):
            o = (y * 11) % len(DESK)
            s.put(y, 0, ((DESK * (W // len(DESK) + 2))[o:o + W]), s.a('desk'))
        rects = s.layout(H, W)
        s.mrect = None
        for n in [n for n in s.WINS if n in rects and n != s.focus] + ([s.focus] if s.focus in rects else []):
            y, x, h, w = rects[n]
            title = s.TITLES[n] + (f" [{T('dry')}]" if n == 'tweaks' and DRY else '') + (f" - {T('go.queued', n=len(s.pend))}" if n == 'tweaks' and s.pend else '')
            s.zone(y, x, h, w, 'focus', n)
            foot = s.FOOTS[n]
            if n == 'stats' and s.mascot.credit and mascotMode(s.mmode) != 'off':
                foot = T('art', who=s.mascot.credit[0])
            inner = s.frame(y, x, h, w, title, n == s.focus, foot)
            s.zone(y, x + w - 3, 1, 3, 'close', n)
            getattr(s, 'draw' + n.capitalize())(*inner)
        s.drawTask(H, W)
        if not flush:
            return
        sc.refresh()
        if paint:
            s.paintMascot()

    @staticmethod
    def hits(a, y, x, h, w):
        return a and a[0] < y + h and y < a[0] + a[2] and a[1] < x + w and x < a[1] + a[3]

    @staticmethod
    def catScaled(cat, side):
        base = catIcon(cat)
        if not base:
            return None
        k = side // max(base[0], base[1])
        return scaleNearest(base, k) if k >= 1 else cover(base, side, side)

    def icon(s, key, wc, hc, dim=False):
        kind, obj = key
        ck = (kind, obj.name if kind == 'big' else obj, wc, hc, dim)
        if ck not in s.iconCache:
            cw, chh = s.mascot.cell
            W, H = wc * cw, hc * chh
            side = min(W, H)
            if kind == 'cat':
                img = s.catScaled(obj, side)
            else:
                if obj.name not in s.realCache:
                    s.realCache[obj.name] = realIcon(obj)
                real = s.realCache[obj.name]
                img = cover(real, side, side) if real else s.catScaled(obj.cat, side)
                img = onBg(img, W, H) if img else None
            s.iconCache[ck] = sixel(shade(img) if dim else img) if img else ''
        return s.iconCache[ck]

    def flip(s):
        s.scr.refresh()
        if s.dimRect:
            s.paintMascot(s.dimRect, True)

    def paintMascot(s, avoid=None, dim=False):
        out = []
        for y, x, w, h, key in s.sprites:
            if not s.hits(avoid, y, x, h, w):
                data = s.icon(key, w, h, dim)
                if data:
                    out.append(f'\x1b[{y + 1};{x + 1}H' + data)
        if s.mrect:
            y, x, w, h = s.mrect
            if not s.hits(avoid, y, x, h, w):
                data = s.mascot.later(mascotMode(s.mmode), y, x, w, h, dim)
                if data:
                    out.append(data)
                elif data == '' and s.mascot.err:
                    s.mrect = None
                    s.say('P-chan', T('say.mascotBroke', e=s.mascot.err), 'bad')
                    s.mascot.err = ''
        if out:
            conWrite(''.join(out))

    def dialog(s, lines, title, buttons=None, sel=0, prog=None, hl=-1, at=None, lineZones=False, icons=()):
        buttons = (T('btn.ok'),) if buttons is None else buttons
        s.draw(paint=False, flush=False)
        s.dhit = []
        H, W = s.scr.getmaxyx()
        w = min(W - 4, max(len(title) + 14, max((len(l) for l in lines), default=0) + 6, sum(len(b) + 6 for b in buttons) + 4, 30 if prog is not None else 0))
        h = min(H - 3, len(lines) + (2 if buttons else 0) + (2 if prog is not None else 0) + 4)
        y0, x0 = at if at else ((H - h) // 2, (W - w) // 2)
        s.modal(y0, x0, h, w)
        iy, ix, ih, iw = s.frame(y0, x0, h, w, title, True)
        s.dhit.append((y0, x0, h, w, ('dialog',)))
        avail = ih - 2 - (2 if buttons else 0) - (2 if prog is not None else 0)
        shown = lines if len(lines) <= avail else lines[:max(0, avail - 1)] + [T('more', n=len(lines) - avail + 1)]
        for i, l in enumerate(shown):
            s.put(iy + 1 + i, ix + 1, (' ' + l).ljust(iw - 2) if i == hl else ' ' + l, s.a('sel') if i == hl else s.a('text'), iw - 2)
            if lineZones:
                s.dhit.append((iy + 1 + i, ix + 1, 1, iw - 2, ('line', i)))
            for m in LINK.finditer(l):
                lx = ix + 2 + m.start()
                if lx < ix + iw - 1:
                    s.put(iy + 1 + i, lx, m.group(), s.a('cyan') | curses.A_UNDERLINE, ix + iw - 1 - lx)
                    s.dhit.append((iy + 1 + i, lx, 1, len(m.group()), ('link', m.group())))
        if prog is not None:
            s.bar(iy + 2 + len(shown), ix + 2, prog, iw - 9, 'on')
            s.put(iy + 2 + len(shown), ix + iw - 6, f'{prog:3d}%', s.a('on'))
        if buttons:
            labs = [f'[ {b} ]' for b in buttons]
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                s.put(iy + ih - 2, bx, l, s.a('btnAct' if i == sel else 'btn'))
                s.dhit.append((iy + ih - 2, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
        s.flip()
        if icons and s.icons:
            conWrite(''.join(f'\x1b[{iy + 2 + i};{ix + 4}H' + s.icon(('cat', 'menu-' + n), 2, 1) for i, n in enumerate(icons[:len(shown)])))
        s.burst = 4

    def tmo(s, ms):
        s.tmoV = ms
        s.scr.timeout(ms)

    def pending(s):
        return bool(s.mascot.busy or s.work.busy or icons.BUSY[0])

    def key(s):
        s.scr.timeout(min(250, s.tmoV) if s.pending() else s.tmoV)
        try:
            k = s.scr.get_wch()
        except curses.error:
            return None
        if k == curses.KEY_RESIZE:
            curses.resize_term(0, 0)
            s.scr.clearok(True)
            applyPalette()
            s.burst = 4
            s.warmWork()
        return k

    def dlgClick(s):
        ev = s.mouseEv()
        if not ev or not ev[2] & curses.BUTTON1_PRESSED:
            return None
        return s.hitAt(s.dhit, ev[1], ev[0])

    def ask(s, lines, title):
        sel = 0
        s.tmo(3000)
        while True:
            s.dialog(lines, title, (T('btn.yes'), T('btn.no')), sel)
            k = s.key()
            if k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'btn':
                    return act[1] == 0
            elif k in (curses.KEY_LEFT, curses.KEY_RIGHT, '\t'):
                sel ^= 1
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                return sel == 0
            elif k in ('y', 'Y', 'н', 'Н'):
                return True
            elif k in ('\x1b', 'n', 'N', 'т', 'Т'):
                return False

    def openLink(s, url):
        href = url if url.startswith('http') else ('mailto:' + url if '@' in url else 'https://' + url)
        try:
            f = os.path.join(tempfile.gettempdir(), 'pienify-link.url')
            with open(f, 'w', encoding='utf-8') as fh:
                fh.write(f'[InternetShortcut]\nURL={href}\n')
            subprocess.Popen(['explorer.exe', f], creationflags=0x08000000)
            s.say('P-chan', T('say.opening', href=href))
        except OSError as e:
            s.say('P-chan', T('say.cannotOpen', href=href, e=e), 'bad')

    def wait(s, lines, title):
        s.tmo(3000)
        while True:
            s.dialog(lines, title)
            k = s.key()
            if k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'link':
                    s.openLink(act[1])
                elif act and act[0] == 'btn':
                    return
            elif k is not None:
                return

    def busy(s, lines, title='pien.exe', prog=None):
        s.dialog(lines, title, (), prog=prog)

    def rescan(s):
        err = []

        def job():
            try:
                probe()
                pfnMap()
            except Exception as e:
                err.append(e)

        th = threading.Thread(target=job, daemon=True)
        th.start()
        old = s.tmoV
        s.tmo(250)
        while th.is_alive():
            s.busy(T('scan'))
            s.key()
        s.tmo(old)
        if err:
            s.say('P-chan', T('say.fail', name='probe', e=err[0]), 'bad')
        s.realCache.clear()
        s.iconCache.clear()
        for t in s.tws:
            t.refresh()
        known = [t for t in s.tws if not t.action and t.state in (True, False)]
        s.say('P-chan', T('say.scanned', n=len(s.tws), on=sum(1 for t in known if t.state is True), off=sum(1 for t in known if t.state is False)))

    def apply(s):
        if not s.pend:
            s.say('P-chan', T('say.nothingQueued'))
            return
        if not ADMIN and not DRY:
            s.wait(T('noadmin'), T('noadmin.title'))
            return
        lst = sorted(s.pend.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
        if not s.confirmApply(lst):
            s.say('P-chan', T('say.later'))
            return
        s.say('Ame', T('say.apply', n=len(lst)), 'cyan')
        ok = bad = 0
        reboot = False
        log = []
        for i, (t, w) in enumerate(lst, 1):
            res, t0 = {}, time.time()
            LIVE.update(line='', pct=None)

            def job(t=t, w=w):
                try:
                    res['note'] = doApply(t, w)
                except Exception as e:
                    res['err'] = e

            th = threading.Thread(target=job, daemon=True)
            th.start()
            s.tmo(250)
            while th.is_alive():
                s.workDialog(t, i, len(lst), ok, bad, log, t0)
                s.key()
            try:
                if 'err' in res:
                    raise res['err']
                note = res.get('note')
                s.say('P-chan', T('say.ok', name=t.label) + (f' ({note})' if note else ''), 'on')
                log.append(('on', T('log.ok', sign='+' if w else '-', name=t.label)))
                ok += 1
                reboot |= t.reboot or 'reboot' in t.tags
            except Exception as e:
                s.say('P-chan', T('say.fail', name=t.label, e=str(e)[:120]), 'bad')
                log.append(('bad', T('log.fail', name=t.label, e=str(e)[:80])))
                bad += 1
        s.workDialog(None, len(lst), len(lst), ok, bad, log)
        time.sleep(0.6)
        s.scr.clearok(True)
        s.pend.clear()
        if DRY:
            for t, w in lst:
                if not t.action:
                    t.state = w
        else:
            s.rescan()
        summary = T('sum.bad' if bad else 'sum.ok', ok=ok, bad=bad) + (T('sum.dry') if DRY else '')
        s.say('P-chan', summary + (T('sum.reboot') if reboot else ''), 'bad' if bad else 'on')
        s.wait([summary] + ([T('done.reboot')] if reboot else []), T('done.titleBad' if bad else 'done.title'))

    def confirmApply(s, lst):
        sel = 0
        s.tmo(3000)
        ents = [(('+ ' if w else '- ') + t.label, 'on' if w else 'bad') for t, w in lst]
        nOn = sum(1 for _, w in lst if w)
        nRb = sum(1 for t, _ in lst if t.reboot or 'reboot' in t.tags)
        nOne = sum(1 for t, w in lst if w and t.off is None and not t.action)
        while True:
            s.draw(paint=False, flush=False)
            s.dhit = []
            H, W = s.scr.getmaxyx()
            colw = min(30, max(len(e) for e, _ in ents) + 3)
            ncols = max(1, min(len(ents), (W - 12) // colw, 4))
            rows = -(-len(ents) // ncols)
            shown = min(rows, max(3, H - 15))
            w = min(W - 4, max(58, ncols * colw + 6))
            h = min(H - 3, shown + 10)
            y0, x0 = (H - h) // 2, (W - w) // 2
            s.modal(y0, x0, h, w)
            iy, ix, ih, iw = s.frame(y0, x0, h, w, T('confirm.title', n=len(lst)) + (f" [{T('dry')}]" if DRY else ''), True)
            s.put(iy + 1, ix + 2, T('count.apply', n=nOn), s.a('on'))
            s.put(iy + 1, ix + 18, T('count.revert', n=len(lst) - nOn), s.a('bad' if len(lst) - nOn else 'dim'))
            s.put(iy + 1, ix + 36, T('confirm.reboot', n=nRb), s.a('pend' if nRb else 'dim'))
            s.put(iy + 2, ix + 2, T('confirm.oneway', n=nOne) if nOne else T('confirm.undoable'), s.a('bad' if nOne else 'dim'), iw - 4)
            hidden = 0
            for k, (e, col) in enumerate(ents):
                c, r = divmod(k, rows)
                if r >= shown:
                    hidden += 1
                    continue
                s.put(iy + 4 + r, ix + 2 + c * colw, e[:colw - 1], s.a(col))
            if hidden:
                s.put(iy + 4 + shown, ix + 2, T('more', n=hidden), s.a('dim'))
            labs = T('confirm.btns')
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                s.put(iy + ih - 2, bx, l, s.a('btnAct' if i == sel else 'btn'))
                s.dhit.append((iy + ih - 2, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.flip()
            k = s.key()
            if k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'btn':
                    return act[1] == 0
            elif k in (curses.KEY_LEFT, curses.KEY_RIGHT, '\t'):
                sel ^= 1
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                return sel == 0
            elif isGo(k) or k in ('y', 'Y', 'н', 'Н'):
                return True
            elif k in ('\x1b', 'n', 'N', 'т', 'Т', 'q', 'Q'):
                return False

    @staticmethod
    def workGeom(H, W):
        w = min(W - 4, max(70, W * 3 // 4))
        h = min(H - 3, max(18, H * 3 // 4))
        y0, x0 = (H - h) // 2, (W - w) // 2
        aw = min((w - 2) // 2 - 2, max(16, (w - 2) * 2 // 5))
        return y0, x0, h, w, aw, (y0 + 2, x0 + 3, aw, h - 4)

    def warmWork(s):
        mode = mascotMode(s.mmode)
        if mode == 'off':
            return
        art = s.workGeom(*s.scr.getmaxyx())[5]
        s.work.later(mode, *art)

    def workDialog(s, t, i, n, ok, bad, log, t0=None):
        s.draw(paint=False, flush=False)
        s.dhit = []
        H, W = s.scr.getmaxyx()
        y0, x0, h, w, aw, art = s.workGeom(H, W)
        s.modal(y0, x0, h, w)
        iy, ix, ih, iw = s.frame(y0, x0, h, w, T('work.title', i=min(i, n), n=n) + (f" [{T('dry')}]" if DRY else ''), True,
                                 T('art', who=s.work.credit[0]) if s.work.credit and mascotMode(s.mmode) != 'off' else '')
        for r in range(ih):
            s.put(iy + r, ix + aw + 3, '│', s.a('dark'))
        rx, rw = ix + aw + 5, iw - aw - 7
        y = iy + 1
        s.put(y, rx, T('work.busy' if t else 'work.done'), s.a('pink'))
        y += 2
        if t:
            s.put(y, rx, t.label, s.a('cyan') | curses.A_BOLD, rw)
            s.put(y + 1, rx, f'[{catName(t.cat)}]', s.a('dim'), rw)
        if t and t0:
            el = int(time.time() - t0)
            sub = f" {LIVE['pct']:.0f}%" if LIVE['pct'] is not None else ''
            s.put(y + 2, rx, SPIN[int(time.time() * 4) % 4] + f' {el // 60}:{el % 60:02d}{sub}  {LIVE["line"]}', s.a('dim'), rw)
        y += 3
        part = (LIVE['pct'] or 0) / 100 if t and t0 else 0
        pct = int((i - 1 + part) * 100 / n) if t else 100
        s.bar(y, rx, pct, max(10, rw - 6), 'on')
        s.put(y, rx + max(10, rw - 6) + 1, f'{pct:3d}%', s.a('on'))
        y += 2
        s.put(y, rx, T('work.ok', n=ok), s.a('on'))
        s.put(y, rx + 9, T('work.failed', n=bad), s.a('bad' if bad else 'dim'))
        s.put(y, rx + 21, T('work.left', n=n - i + (1 if t else 0)), s.a('dim'))
        y += 2
        room = iy + ih - 1 - y
        for k, (col, line) in enumerate(log[-room:] if room > 0 else []):
            s.put(y + k, rx, line, s.a(col), rw)
        s.flip()
        s.burst = 4
        mode = mascotMode(s.mmode)
        if mode != 'off' and (not t0 or time.time() - s.artT > 2):
            s.artT = time.time()
            try:
                conWrite(s.work.render(mode, *art))
            except Exception:
                pass

    def toggle(s, t):
        if t in s.pend:
            del s.pend[t]
        elif t.action:
            s.pend[t] = True
        elif t.state == NA:
            s.say('P-chan', T('say.na', name=t.label))
        elif t.state is True:
            if t.off is None and not DRY:
                s.say('P-chan', T('say.oneway', name=t.label), 'bad')
            else:
                s.pend[t] = False
        else:
            req = s.missing(t)
            if req:
                s.say('P-chan', T('say.requires', name=req.label), 'bad')
                return
            rivals = [o for o in s.tws if t.group and o is not t and o.group == t.group]
            busy = [o for o in rivals if o.state is True and s.pend.get(o) is not False]
            if busy:
                s.say('P-chan', T('say.group', name=busy[0].label), 'bad')
                return
            for o in rivals:
                if s.pend.get(o) is True:
                    del s.pend[o]
            s.pend[t] = True

    def missing(s, t):
        req = t.requires and next((o for o in s.tws if tid(o) == t.requires), None)
        return req if req and req.state is not True else None

    def recommend(s, cats):
        n = 0
        for t in s.tws:
            if t.cat in cats and t.rec and not t.action and t.state is False and t not in s.pend:
                s.pend[t] = True
                n += 1
        s.say('P-chan', T('say.recommended' if n else 'say.recommended0', n=n))

    def selectAll(s, cats):
        ts = [t for t in s.tws if t.cat in cats and not t.action and t.state is False and not s.missing(t)]
        taken = {o.group for o in s.tws if o.group and o.state is True}
        ts = [t for i, t in enumerate(ts) if not t.group or (t.group not in taken and all(o.group != t.group for o in ts[:i]))]
        if not ts:
            s.say('P-chan', T('say.nothingLeft'))
        elif all(s.pend.get(t) is True for t in ts):
            for t in ts:
                s.pend.pop(t, None)
            s.say('P-chan', T('say.unselected', n=len(ts)))
        else:
            for t in ts:
                s.pend[t] = True
            opt = sum(1 for t in ts if not t.rec)
            s.say('P-chan', T('say.selectedOpt' if opt else 'say.selected', n=len(ts), opt=opt), 'pend' if opt else 'text')

    def prompt(s, title, label, value=''):
        s.tmo(3000)
        while True:
            s.dialog([label, '', '> ' + value + '_'], title, (T('btn.ok'), T('btn.cancel')))
            k = s.key()
            if k is None:
                continue
            if k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'btn':
                    return (value.strip() or None) if act[1] == 0 else None
            elif k in ('\n', '\r', curses.KEY_ENTER):
                return value.strip() or None
            elif k == '\x1b':
                return None
            elif k in (curses.KEY_BACKSPACE, '\b', '\x7f', '\x08'):
                value = value[:-1]
            elif isinstance(k, str) and k.isprintable() and len(value) < 40:
                value += k

    def templates(s):
        sel, msg = 0, ''
        s.tmo(3000)
        while True:
            tpls = builtins(s.tws) + userList()
            sel = max(0, min(sel, len(tpls) - 1))
            tp = tpls[sel]
            q = plan(tp, s.tws)
            nOn = sum(1 for w in q.values() if w)
            nOne = sum(1 for t, w in q.items() if w and t.off is None)
            s.draw(paint=False, flush=False)
            s.dhit = []
            H, W = s.scr.getmaxyx()
            w, h = min(W - 4, 100), min(H - 3, max(20, len(tpls) + 10))
            y0, x0 = (H - h) // 2, (W - w) // 2
            s.modal(y0, x0, h, w)
            iy, ix, ih, iw = s.frame(y0, x0, h, w, T('tpl.title'), True, T('tpl.foot'))
            lw = 26
            for r in range(ih):
                s.put(iy + r, ix + lw + 1, '│', s.a('dark'))
            for i, t in enumerate(tpls[:ih - 2]):
                mine = 'file' in t
                lab = (' ~ ' if mine else '   ') + t['name']
                s.put(iy + 1 + i, ix + 1, lab[:lw - 1].ljust(lw - 1), s.a('sel') if i == sel else (s.a('cyan') if mine else s.a('text')))
                s.dhit.append((iy + 1 + i, ix + 1, 1, lw - 1, ('line', i)))
            rx, rw = ix + lw + 3, iw - lw - 4
            y = iy + 1
            s.put(y, rx, tp['name'], s.a('pink') | curses.A_BOLD, rw)
            for line in textwrap.wrap(tp.get('desc', ''), rw)[:4]:
                y += 1
                s.put(y, rx, line, s.a('dim'), rw)
            y += 2
            s.put(y, rx, T('count.apply', n=nOn), s.a('on'))
            s.put(y, rx + 16, T('count.revert', n=len(q) - nOn), s.a('bad' if len(q) - nOn else 'dim'))
            s.put(y, rx + 34, T('tpl.oneway', n=nOne), s.a('bad' if nOne else 'dim'))
            y += 1
            s.put(y, rx, T('tpl.replaces' if s.pend else 'tpl.fills'), s.a('dim'), rw)
            y += 2
            room = iy + ih - 3 - y
            items = sorted(q.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
            cols = max(1, rw // 30)
            for n, (t, wnt) in enumerate(items[:room * cols]):
                c, r = divmod(n, room)
                s.put(y + r, rx + c * 30, (('+ ' if wnt else '- ') + t.label)[:29], s.a('on' if wnt else 'bad'))
            if len(items) > room * cols:
                s.put(iy + ih - 3, rx, T('more', n=len(items) - room * cols), s.a('dim'))
            if msg:
                s.put(iy + ih - 3, rx + rw // 2, msg[:rw // 2], s.a('pend'))
            labs = T('tpl.btns')
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                dis = i == 2 and 'file' not in tp
                s.put(iy + ih - 1, bx, l, s.a('dim') if dis else s.a('btnAct' if i == 0 else 'btn'))
                s.dhit.append((iy + ih - 1, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.flip()
            k = s.key()
            act = None
            if k == curses.KEY_MOUSE:
                ev = s.mouseEv()
                if ev:
                    hit = s.hitAt(s.dhit, ev[1], ev[0])
                    if ev[2] & curses.BUTTON1_PRESSED and hit:
                        if hit[0] == 'line':
                            act = 'load' if hit[1] == sel and s.dblClick(('tpl', sel)) else None
                            sel = hit[1]
                        elif hit[0] == 'btn':
                            act = ['load', 'save', 'del', 'close'][hit[1]]
                    elif ev[2] & (curses.BUTTON4_PRESSED | curses.BUTTON5_PRESSED):
                        sel += -1 if ev[2] & curses.BUTTON4_PRESSED else 1
            elif k in (curses.KEY_UP, 'k', 'л'):
                sel = (sel - 1) % len(tpls)
            elif k in (curses.KEY_DOWN, 'j', 'о'):
                sel = (sel + 1) % len(tpls)
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER, 'l', 'L'):
                act = 'load'
            elif k in ('s', 'S', 'ы', 'Ы'):
                act = 'save'
            elif k in (curses.KEY_DC, 'd', 'D', 'в', 'В'):
                act = 'del'
            elif k in ('\x1b', 'q', 'Q', 't', 'T'):
                act = 'close'
            if act == 'close':
                return
            if act == 'load':
                s.pend = dict(q)
                s.say('P-chan', T('say.tplLoaded' if q else 'say.tplEmpty', name=tp['name'], n=len(q)), 'on')
                return
            if act == 'save':
                want = [tid(t) for t in s.tws if not t.action and ((t.state is True and s.pend.get(t) is not False) or s.pend.get(t) is True)]
                name = s.prompt(T('tpl.saveTitle'), T('tpl.saveLabel', n=len(want)))
                if name:
                    save(name, want)
                    msg = T('tpl.saved', name=name)
                    s.say('P-chan', T('say.tplSaved', name=name, n=len(want)), 'on')
            if act == 'del' and 'file' in tp and s.ask([T('tpl.delAsk', name=tp['name'])], T('tpl.delTitle')):
                try:
                    os.remove(tp['file'])
                    msg = T('tpl.deleted')
                except OSError as e:
                    msg = T('tpl.delFailed', e=e)

    def help(s):
        s.textView(T('help.title'), T('credits.foot'), [T('guide.head'), ''] + T('help'), s.guide)

    def details(s, t):
        H, W = s.scr.getmaxyx()
        s.wait(textwrap.wrap(t.desc, min(70, W - 10)) + ['', T('details.cat', cat=catName(t.cat))], t.label)

    @staticmethod
    def richText(paras):
        rich = []
        for p in paras:
            disp, spans, pos = '', [], 0
            for m in MDLINK.finditer(p):
                disp += p[pos:m.start()]
                spans.append((len(disp), len(disp) + len(m[1]), m[2]))
                disp += m[1]
                pos = m.end()
            disp += p[pos:]
            spans += [(m.start(), m.end(), m.group()) for m in LINK.finditer(disp) if not any(a < m.end() and m.start() < b for a, b, _ in spans)]
            rich.append((disp, spans, '   ' if p.startswith(' - ') else ''))
        return rich

    @staticmethod
    def flow(rich, rw):
        lines = []
        for disp, spans, ind in rich:
            cur, pre, first = None, '', True
            for m in re.finditer(r'\S+', disp):
                if cur and m.end() - cur[1] + len(pre) > rw:
                    lines.append(tuple(cur))
                    cur, pre = None, ind
                if cur is None:
                    cur = [disp, 0 if first else m.start(), m.end(), pre, spans]
                    first = False
                else:
                    cur[2] = m.end()
            lines.append(tuple(cur) if cur else (disp, 0, 0, '', spans))
        return lines

    def drawRich(s, lines, y, rx, rw, rows, off=0):
        for i, (disp, a, b, pre, spans) in enumerate(lines[off:off + rows]):
            x0 = rx + len(pre)
            s.put(y + i, x0, disp[a:b], s.a('pink' if off + i == 0 else 'text'), rw - len(pre))
            for sa, sb, url in spans:
                lo, hi = max(sa, a), min(sb, b)
                if lo < hi:
                    s.put(y + i, x0 + lo - a, disp[lo:hi], s.a('cyan') | curses.A_UNDERLINE, rw - len(pre) - (lo - a))
                    s.dhit.append((y + i, x0 + lo - a, 1, hi - lo, ('link', url)))

    def artGeom(s, title, foot, art, wmax=124):
        _, (iy, ix, ih, iw) = s.bigBox(title, foot, wmax)
        mode = mascotMode(s.mmode) if art and art.found else 'off'
        aw = (iw - 3) * 2 // 5 if mode != 'off' and iw >= 70 else 0
        for r in range(ih if aw else 0):
            s.put(iy + r, ix + aw + 1, '│', s.a('dark'))
        return iy, ix, ih, iw, aw, ix + aw + (3 if aw else 2), iw - aw - (5 if aw else 4), mode

    def paintArt(s, art, mode, iy, ix, aw, ih):
        if not aw:
            return
        try:
            conWrite(art.render(mode, iy + 1, ix + 1, aw - 1, ih - 2))
        except Exception as e:
            art.found = False
            s.say('P-chan', T('say.artBroke', e=e), 'bad')

    def textView(s, title, foot, paras, art):
        rich = s.richText(paras)
        off = 0
        s.tmo(3000)
        try:
            while True:
                iy, ix, ih, iw, aw, rx, rw, mode = s.artGeom(title, foot, art)
                lines = s.flow(rich, rw)
                rows = ih - 2
                off = max(0, min(off, len(lines) - rows))
                s.drawRich(lines, iy + 1, rx, rw, rows, off)
                if off:
                    s.put(iy, ix + iw - 4, '^^^', s.a('dim'))
                if off + rows < len(lines):
                    s.put(iy + ih - 1, ix + iw - 4, 'vvv', s.a('dim'))
                s.flip()
                s.paintArt(art, mode, iy, ix, aw, ih)
                k = s.key()
                if k == curses.KEY_MOUSE:
                    ev = s.mouseEv()
                    hit = s.hitAt(s.dhit, ev[1], ev[0]) if ev else None
                    if ev and ev[2] & curses.BUTTON4_PRESSED:
                        off -= 3
                    elif ev and ev[2] & curses.BUTTON5_PRESSED:
                        off += 3
                    elif ev and ev[2] & curses.BUTTON1_PRESSED:
                        if hit and hit[0] == 'link':
                            s.openLink(hit[1])
                        elif not hit:
                            return
                elif k in (curses.KEY_UP, 'k', 'л'):
                    off -= 1
                elif k in (curses.KEY_DOWN, 'j', 'о'):
                    off += 1
                elif k == curses.KEY_PPAGE:
                    off -= rows
                elif k == curses.KEY_NPAGE:
                    off += rows
                elif k is not None:
                    return
        finally:
            s.scr.clearok(True)
            s.burst = 4

    def credits(s):
        paras = []
        for p in T('credits', version=VERSION, artists='{artists}'):
            if p != '{artists}':
                paras.append(p)
                continue
            n = len(paras)
            for c in (m.credit for m in (s.mascot, s.work, s.guide) if m.credit):
                url = next((l for l in c[1:] if LINK.fullmatch(l)), None)
                paras.append(f' - [{c[0]}]({url})' + '  '.join([''] + [l for l in c[1:] if l != url]) if url else ' - ' + '  '.join(c))
            if len(paras) == n:
                paras.append(T('credits.noArt'))
        if not hasattr(s, 'cart'):
            s.cart = Mascot('credits')
            s.cart.whole, s.cart.cell = True, s.mascot.cell
        s.textView(T('credits.title'), T('credits.foot'), paras, s.cart)

    def wizard(s):
        cfg = loadCfg()
        if DRY or MODE != 'persistent' or cfg.get('wizard'):
            return
        want = [t for t in s.tws if 'wizard' in t.tags and t.state is False and s.ask([T('wiz.add', name=t.label), t.desc], T('wiz.title'))]
        for t in want:
            try:
                doApply(t, True)
                s.say('P-chan', T('say.ok', name=t.label), 'on')
            except Exception as e:
                s.say('P-chan', T('say.fail', name=t.label, e=e), 'bad')
        for t in s.tws:
            if 'wizard' in t.tags:
                t.refresh()
        cfg['wizard'] = True
        saveCfg(cfg)

    def setLang(s, code):
        lang.use(code)
        if MODE == 'persistent':
            cfg = loadCfg()
            cfg['lang'] = code
            saveCfg(cfg)
        s.TITLES = {n: T('title.' + n) for n in s.WINS}
        s.FOOTS = {n: T('foot.' + n) for n in s.WINS}
        s.sys = sysLines()
        for t in s.tws:
            t.tr()
        s.chat, s.chatOff = [], 0
        s.greet()

    def flag(s, code, mode, wc, hc):
        key = ('flag', code, mode, wc, hc)
        if key not in s.iconCache:
            out = ''
            try:
                img = pngLoad(os.path.join(FLAGS, code + '.png'))
                cw, ch = s.mascot.cell if mode == 'sixel' else (1, 2)
                img = fit(img, wc * cw, hc * ch)
                out = (img, -(-img[0] // cw))
            except OSError:
                pass
            s.iconCache[key] = out
        return s.iconCache[key]

    def pickLang(s):
        langs = lang.available()
        if len(langs) < 2:
            return
        sel = next((i for i, l in enumerate(langs) if l[0] == lang.CODE), 0)
        mode = mascotMode(s.mmode)
        fw, fh = 8, 2
        s.tmo(3000)
        pick = None
        try:
            while pick is None:
                s.draw(paint=False, flush=False)
                s.dhit = []
                H, W = s.scr.getmaxyx()
                title = ' / '.join(dict.fromkeys(p for _, _, p in langs if p)) or 'language'
                w = min(W - 4, max(len(title) + 14, max(len(n) for _, n, _ in langs) + fw + 12))
                h = min(H - 3, len(langs) * (fh + 1) + 3)
                y0, x0 = (H - h) // 2, (W - w) // 2
                s.modal(y0, x0, h, w)
                iy, ix, ih, iw = s.frame(y0, x0, h, w, title, True, 'Enter OK')
                art = []
                for i, (code, name, _) in enumerate(langs):
                    y = iy + 1 + i * (fh + 1)
                    if y + fh > iy + ih:
                        break
                    att = s.a('sel') if i == sel else s.a('text')
                    for r in range(fh):
                        s.put(y + r, ix + 1, ' ' * (iw - 2), att)
                    f = s.flag(code, mode, fw, fh) if mode != 'off' else ''
                    if f:
                        art.append((y, ix + 2 + max(0, (fw - f[1]) // 2), f[0]))
                    else:
                        s.put(y, ix + 2, f'[{code.upper()}]', att)
                    s.put(y, ix + fw + 4, name, att | curses.A_BOLD)
                    s.put(y + 1, ix + fw + 4, code, att if i == sel else s.a('dim'))
                    s.dhit.append((y, ix + 1, fh, iw - 2, ('line', i)))
                s.flip()
                if art:
                    conWrite(''.join(f'\x1b[{y + 1};{x + 1}H' + sixel(img) if mode == 'sixel' else blocks(img, y + 1, x + 1) for y, x, img in art))
                k = s.key()
                if k == curses.KEY_MOUSE:
                    ev = s.mouseEv()
                    hit = s.hitAt(s.dhit, ev[1], ev[0]) if ev else None
                    if ev and ev[2] & curses.BUTTON1_PRESSED and hit and hit[0] == 'line':
                        sel = pick = hit[1]
                    elif ev and ev[2] & (curses.BUTTON4_PRESSED | curses.BUTTON5_PRESSED):
                        sel = (sel + (-1 if ev[2] & curses.BUTTON4_PRESSED else 1)) % len(langs)
                elif k in (curses.KEY_UP, 'k', 'л', curses.KEY_LEFT):
                    sel = (sel - 1) % len(langs)
                elif k in (curses.KEY_DOWN, 'j', 'о', curses.KEY_RIGHT, '\t'):
                    sel = (sel + 1) % len(langs)
                elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                    pick = sel
                elif k == '\x1b':
                    return
        finally:
            s.scr.clearok(True)
            s.burst = 4
        s.setLang(langs[pick][0])

    def welcome(s):
        langs = lang.available() or [(lang.CODE, lang.CODE, '')]
        sel = next((i for i, l in enumerate(langs) if l[0] == lang.CODE), 0)
        full = s.alwaysMax()
        s.tmo(3000)
        try:
            while True:
                iy, ix, ih, iw, aw, rx, rw, mode = s.artGeom(T('welcome.title'), T('welcome.foot'), s.guide, 110)
                lines = s.flow(s.richText(T('welcome')), rw)
                rows = max(0, ih - 9)
                s.drawRich(lines, iy + 1, rx, rw, rows)
                y = iy + 2 + min(rows, len(lines))
                s.put(y, rx, T('welcome.lang'), s.a('dim'))
                x, flags = rx + len(T('welcome.lang')) + 1, []
                for i, (code, name, _) in enumerate(langs):
                    f = s.flag(code, mode, 3, 1) if mode == 'sixel' else ''
                    lab = f'    {name} ' if f else f' [{code.upper()}] {name} '
                    s.put(y, x, lab, s.a('sel') if i == sel else s.a('text'))
                    if f:
                        flags.append((y, x + 1, f[0]))
                    s.dhit.append((y, x, 1, len(lab), ('lang', i)))
                    x += len(lab) + 1
                y += 2
                box = f"[{'x' if full else ' '}] {T('welcome.full')}"
                s.put(y, rx, box, s.a('on' if full else 'text'), rw)
                s.dhit.append((y, rx, 1, len(box), ('full',)))
                go = T('welcome.go')
                s.put(y + 2, rx, go, s.a('btnAct'))
                s.dhit.append((y + 2, rx, 1, len(go), ('go',)))
                s.flip()
                s.paintArt(s.guide, mode, iy, ix, aw, ih)
                if flags:
                    conWrite(''.join(f'\x1b[{fy + 1};{fx + 1}H' + sixel(img) for fy, fx, img in flags))
                k = s.key()
                act = None
                if k == curses.KEY_MOUSE:
                    ev = s.mouseEv()
                    act = s.hitAt(s.dhit, ev[1], ev[0]) if ev and ev[2] & curses.BUTTON1_PRESSED else None
                elif k in (curses.KEY_LEFT, curses.KEY_RIGHT, '\t'):
                    act = ('lang', (sel + (-1 if k == curses.KEY_LEFT else 1)) % len(langs))
                elif k in ('f', 'F', 'а', 'А', ' '):
                    act = ('full',)
                elif k in ('\n', '\r', '\x1b', curses.KEY_ENTER):
                    act = ('go',)
                if act and act[0] == 'lang' and act[1] != sel:
                    sel = act[1]
                    lang.use(langs[sel][0])
                    s.scr.clearok(True)
                elif act and act[0] == 'full':
                    full = not full
                elif act and act[0] == 'go':
                    break
        finally:
            s.scr.clearok(True)
            s.burst = 4
        s.setLang(langs[sel][0])
        if MODE == 'persistent':
            cfg = loadCfg()
            cfg['welcomed'], cfg['maximized'] = True, full
            cfg.pop('fullscreen', None)
            saveCfg(cfg)
        if full:
            s.goMax()

    def waitResize(s):
        s.tmo(100)
        for _ in range(15):
            if s.key() == curses.KEY_RESIZE:
                break

    @staticmethod
    def alwaysMax():
        cfg = loadCfg()
        return bool(cfg.get('maximized', cfg.get('fullscreen')))

    def saveMax(s, on):
        if MODE == 'persistent':
            cfg = loadCfg()
            cfg['maximized'] = on
            cfg.pop('fullscreen', None)
            saveCfg(cfg)

    def goMax(s):
        if winState() not in (None, 'max', 'full'):
            maximize()
            s.waitResize()

    def askMaximize(s):
        if winState() in (None, 'max', 'full'):
            return
        sel = 0
        s.tmo(500)
        while True:
            s.dialog(T('max'), T('max.title'), tuple(T('max.btns')), sel)
            k = s.key()
            pick = None
            if k is None:
                if winState() in ('max', 'full'):
                    return
            elif k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'btn':
                    pick = act[1]
            elif k == curses.KEY_LEFT:
                sel = (sel - 1) % 3
            elif k in (curses.KEY_RIGHT, '\t'):
                sel = (sel + 1) % 3
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                pick = sel
            elif k in ('m', 'M', 'ь', 'Ь', 'y', 'Y'):
                pick = 0
            elif k in ('\x1b', 'c', 'C', 'n', 'N'):
                pick = 1
            elif k in ('f', 'F', 'а', 'А'):
                pick = 2
            if pick == 0:
                maximize()
                s.waitResize()
                return
            if pick == 1:
                return
            if pick == 2:
                s.saveMax(True)
                s.goMax()
                return

    def loop(s):
        s.draw(paint=False, flush=False)
        if s.mrect:
            for dim in (True, False):
                s.mascot.later(mascotMode(s.mmode), *s.mrect, dim)
        if s.alwaysMax():
            s.goMax()
        else:
            s.askMaximize()
        if not loadCfg().get('welcomed'):
            s.welcome()
        elif not lang.chosen():
            s.pickLang()
        s.rescan()
        s.warmWork()
        s.wizard()
        if not ADMIN and not DRY:
            s.wait(T('ro'), T('ro.title'))
        while True:
            if s.dlgClr:
                s.scr.clearok(True)
                s.burst = 4
            s.dlgClr = None
            if icons.VERSION[0] != s.iconVer:
                s.iconVer = icons.VERSION[0]
                s.realCache = {k: v for k, v in s.realCache.items() if v}
                s.iconCache = {k: v for k, v in s.iconCache.items() if k[0] != 'big'}
            s.draw()
            s.tmo(250 if s.burst or s.pending() else 3000)
            k = s.key()
            if k is None:
                s.burst = max(0, s.burst - 1)
                continue
            if k == '\x03':
                return
            if k == curses.KEY_MOUSE:
                r = s.mouse()
                if r == 'go':
                    s.apply()
                elif r == 'quit' and (not s.pend or s.ask(T('quit', n=len(s.pend)), T('quit.title'))):
                    return
                continue
            its = s.items()
            s.focus = 'tweaks'
            if k in ('\t', curses.KEY_BTAB):
                s.pane ^= 1
            elif k in ('a', 'A', 'ф', 'Ф', '\x01'):
                s.selectAll([s.cats[s.ci]])
            elif k in ('t', 'T', 'е', 'Е'):
                s.templates()
            elif k in (curses.KEY_UP, 'k', 'л'):
                if s.pane == 0:
                    s.ci = max(0, s.ci - 1)
                    s.ti = s.top = 0
                else:
                    s.ti = max(0, s.ti - 1)
            elif k in (curses.KEY_DOWN, 'j', 'о'):
                if s.pane == 0:
                    s.ci = min(len(s.cats) - 1, s.ci + 1)
                    s.ti = s.top = 0
                else:
                    s.ti = min(len(its) - 1, s.ti + 1)
            elif k == curses.KEY_PPAGE:
                s.ti = max(0, s.ti - 10)
            elif k == curses.KEY_NPAGE:
                s.ti = min(len(its) - 1, s.ti + 10)
            elif k == curses.KEY_HOME:
                s.ti = 0
            elif k == curses.KEY_END:
                s.ti = len(its) - 1
            elif k in (curses.KEY_LEFT, 'h', 'р'):
                s.pane, s.focus = 0, 'tweaks'
            elif k in (curses.KEY_RIGHT, 'l', 'д'):
                s.pane, s.focus = 1, 'tweaks'
            elif k == ' ':
                if s.pane == 0:
                    s.pane = 1
                elif its:
                    s.toggle(its[s.ti])
            elif k in ('\n', '\r', curses.KEY_ENTER):
                if s.pane == 0:
                    s.pane = 1
                elif its:
                    s.details(its[s.ti])
            elif isGo(k):
                s.apply()
            elif k in ('c', 'C', 'с', 'С'):
                s.recommend([s.cats[s.ci]])
            elif k in ('p', 'P', 'з', 'З'):
                s.recommend(s.cleanCats)
            elif k in ('u', 'U', 'г', 'Г'):
                s.pend.clear()
                s.say('P-chan', T('say.queueCleared'))
            elif k in ('r', 'R', 'к', 'К'):
                s.rescan()
            elif k == '?':
                s.help()
            elif k in ('i', 'I', 'ш', 'Ш'):
                s.credits()
            elif k in ('q', 'Q', 'й', 'Й', '\x1b'):
                if not s.pend or s.ask(T('quit', n=len(s.pend)), T('quit.title')):
                    return

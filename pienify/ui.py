import ctypes, curses, os, re, shutil, subprocess, textwrap, threading, time
from ctypes import wintypes
from .config import ADMIN, DRY, HOME, MODE, VERSION, loadCfg, saveCfg
from . import icons
from .icons import catIcon, pfnMap, realIcon
from .images import cover, onBg, scaleNearest, sixel
from .mascot import Mascot
from .sysutil import HKLM, probe, regGet
from .term import applyPalette, conWrite, isGo, mascotMode, maximize, winState
from .templates import builtins, plan, save, tid, userList
from .tweaks import NA, R, doApply


GAUGES = [('BLOAT', ('Apps', 'Components')), ('SPYING', ('Telemetry', 'Copilot & AI')), ('NAGS', ('Ads & nags', 'Search', 'Updates', 'Edge'))]


FACES = ['(^_^)', '(^_^)', '(o_o)', '(-_-;)', '(;_;)', 'pien (;_;)']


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
            f"build {b}.{regGet(HKLM, cv, 'UBR')}",
            f"{drv} {du.free / 2**30:.0f}/{du.total / 2**30:.0f}G free  RAM {m.tp / 2**30:.0f}G"]


class UI:
    WINS = ['tweaks', 'stats', 'chat']
    TITLES = {'tweaks': 'Tweaks.exe', 'stats': 'stats.exe', 'chat': 'pienChat'}
    FOOTS = {'tweaks': 'Space toggle  A all  T templates  G go  Tab pane  ? help', 'stats': 'I credits', 'chat': 'wheel scrolls'}

    def __init__(s, scr, tws, mascot, work):
        s.scr, s.tws, s.mascot, s.work = scr, tws, mascot, work
        s.sys = sysLines()
        s.mmode = 'auto'
        s.mrect = None
        s.cats = []
        for t in tws:
            if t.cat not in s.cats:
                s.cats.append(t.cat)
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
        s.dlgClr = None
        s.hit, s.dhit, s.lastClick = [], [], (0, None)
        try:
            curses.mousemask(curses.ALL_MOUSE_EVENTS)
            curses.mouseinterval(0)
        except curses.error:
            pass
        s.say('P-chan', 'hi Ame-chan~ lemme look at your computah first pls (o_o)')
        if DRY:
            s.say('P-chan', 'DRY RUN: I will pretend to do everything and touch nothing. promise (^_^)', 'pend')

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
        elif a0 == 'tab' and s.small:
            s.focus = act[1]
        elif a0 == 'tab':
            if act[1] == 'stats':
                s.credits()
            elif act[1] == 'chat':
                s.chatView()
            elif s.queueView() == 'go':
                return 'go'
        elif a0 == 'close' and act[1] == 'tweaks':
            return 'quit'
        elif a0 == 'start':
            return s.startMenu()
        elif a0 == 'go':
            return 'go'
        elif a0 == 'pet':
            s.say('P-chan', ['nya... (^_^)', 'pien (;_;)', 'Ame, did you remove Copilot yet?', 'more debloat. MORE.',
                           'I was watching you click things (o_o)', 'headpats accepted (^_^)'][int(time.time()) % 6])
        return None

    def startMenu(s):
        acts = [('Apply queue', s.apply), ('Queue...', lambda: s.queueView() == 'go' and s.apply()), ('Templates...', s.templates),
                ('Chat log', s.chatView), ('Recommend everything', lambda: s.recommend(s.cats)),
                ('Select all everywhere', lambda: s.selectAll(s.cats)), ('Clear queue', lambda: (s.pend.clear(), s.say('P-chan', 'queue cleared'))),
                ('Rescan system', s.rescan), ('Help', s.help), ('Credits', s.credits), ('Quit', None)]
        sel = 0
        s.scr.timeout(3000)
        while True:
            H, W = s.scr.getmaxyx()
            h = len(acts) + 4
            s.dialog([f' {n}' for n, _ in acts], 'pien menu', (), hl=sel, at=(max(1, H - 1 - h - 1), 0), lineZones=True)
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

    def gauge(s, cats):
        ts = [t for t in s.tws if t.cat in cats and not t.action and t.state in (True, False) and t.rec]
        return 0 if not ts else round(100 * sum(1 for t in ts if t.state is False) / len(ts))

    def gauges(s):
        return [(n, s.gauge(c)) for n, c in GAUGES]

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
        s.small = not (W >= 100 and H >= 24)
        if not s.small:
            sw = 34
            tw = W - sw - 5
            hs = min(max(13, (H - 3) * 3 // 4), H - 9)
            return {'tweaks': (1, 1, H - 3, tw), 'stats': (1, tw + 3, hs, sw), 'chat': (hs + 2, tw + 3, H - 4 - hs, sw)}
        return {s.focus: (1, 1, H - 3, W - 3)}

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
        if s.ci < s.ctop:
            s.ctop = s.ci
        if s.ci >= s.ctop + lh:
            s.ctop = s.ci - lh + 1
        for r in range(lh):
            i = s.ctop + r
            if i >= len(s.cats):
                break
            cat = s.cats[i]
            ts = [t for t in s.tws if t.cat == cat]
            done = sum(1 for t in ts if t.state is True)
            npend = sum(1 for t in ts if t in s.pend)
            right = (f'+{npend} ' if npend else '') + f'{done}/{len(ts)}'
            ox = 3 if s.icons else 0
            label = f' {cat}'[:lw - ox - len(right) - 2].ljust(lw - ox - len(right) - 1) + right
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
            s.put(iy + r, rx + 3, ('] ' + t.name)[:rw - 7].ljust(rw - 7) + tags + ' ', base, rw - 3)
            s.zone(iy + r, rx, 1, rw, 'item', i)
            s.zone(iy + r, rx, 1, 4, 'check', i)
        bw, bh = 16, 3
        dx = 8 if s.icons else 0
        tw = iw - bw - 5 - dx
        if its:
            t = its[s.ti]
            y = iy + lh + 1
            st = 'one-shot action' if t.action else {True: 'applied', False: 'not applied', NA: 'not on this system', None: 'unknown'}.get(t.state, '?')
            flags = [st, ['safe', 'careful', 'risky'][t.risk], 'recommended' if t.rec else 'optional']
            if t.reboot:
                flags.append('reboot')
            if t.off is None and not t.action:
                flags.append('one-way')
            if s.icons:
                s.sprites.append((y + 1, ix + 1, 6, 3, ('big', t)))
            s.put(y, ix + 1 + dx, t.name, s.a('cyan'), tw)
            s.put(y, ix + len(t.name) + 3 + dx, '| ' + ' | '.join(flags), s.a('dim'), max(0, tw - len(t.name) - 3))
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
        s.put(y + h // 2, x, 'GO! >>'.center(w), att | curses.A_BOLD)
        s.put(y + h - 1, x, (f'{n} queued' if n else 'queue empty').center(w), att)
        s.zone(y, x, h, w, 'go')

    def drawStats(s, iy, ix, ih, iw):
        for i, l in enumerate(s.sys):
            s.put(iy + i, ix + 1, l, s.a('dim'), iw - 2)
        g = s.gauges()
        y = iy + len(s.sys) + 1
        bw = max(4, iw - 14)
        for n, v in g:
            col = 'on' if v < 25 else ('pend' if v < 60 else 'bad')
            s.put(y, ix + 1, f'{n:<7}', s.a('pink'))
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

    def bigBox(s, title, foot, wmax=110):
        s.draw(paint=False, flush=False)
        s.veil()
        s.dhit = []
        H, W = s.scr.getmaxyx()
        w, h = min(W - 4, wmax), max(10, H - 5)
        y0, x0 = 2, (W - w) // 2
        if s.dlgClr != ('veil', y0, x0, h, w):
            s.dlgClr = ('veil', y0, x0, h, w)
            s.scr.clearok(True)
        s.dhit.append((y0, x0, h, w, ('dialog',)))
        return (y0, x0, h, w), s.frame(y0, x0, h, w, title, True, foot)

    def chatView(s):
        off = 0
        s.scr.timeout(3000)
        while True:
            rect, (iy, ix, ih, iw) = s.bigBox('pienChat - full log', 'Up/Down PgUp/PgDn Home/End wheel  Esc close')
            off, total = s.renderChat(iy, ix, ih, iw, off)
            s.scr.refresh()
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
        s.scr.timeout(3000)
        while True:
            items = sorted(s.pend.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
            if not items:
                s.say('P-chan', 'queue is empty (^_^)')
                return None
            sel = max(0, min(sel, len(items) - 1))
            rect, (iy, ix, ih, iw) = s.bigBox(f'queue - {len(items)} change(s)', 'Space/Del unqueue  C clear  G go  Esc close')
            rows = ih - 4
            top = max(0, min(top, sel, len(items) - rows))
            if sel >= top + rows:
                top = sel - rows + 1
            nOn = sum(1 for _, w in items if w)
            s.put(iy, ix + 2, f'+{nOn} to apply', s.a('on'))
            s.put(iy, ix + 18, f'-{len(items) - nOn} to revert', s.a('bad' if len(items) - nOn else 'dim'))
            for r in range(rows):
                i = top + r
                if i >= len(items):
                    break
                t, w = items[i]
                line = f" {'+' if w else '-'} {t.name}".ljust(iw - 26) + f'[{t.cat}]'
                s.put(iy + 2 + r, ix + 1, line[:iw - 2].ljust(iw - 2), s.a('sel') if i == sel else s.a('on' if w else 'bad'))
                s.dhit.append((iy + 2 + r, ix + 1, 1, iw - 2, ('line', i)))
            labs = ['[ Unqueue ]', '[ Clear all ]', '[ Go! ]', '[ Close ]']
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                s.put(iy + ih - 1, bx, l, s.a('btnAct' if i == 2 else 'btn'))
                s.dhit.append((iy + ih - 1, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.scr.refresh()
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
                s.say('P-chan', 'queue cleared')
                return None
            if act == 'del':
                t = items[sel][0]
                s.pend.pop(t, None)
                s.say('P-chan', f'unqueued {t.name}')

    def drawTask(s, H, W):
        y = H - 1
        s.put(y, 0, ' ' * W, s.a('task'))
        s.put(y, 0, ' pien ', s.a('clock') | curses.A_BOLD)
        s.zone(y, 0, 1, 6, 'start')
        x = 7
        for n in s.WINS:
            tab = f' {s.TITLES[n]} '
            s.put(y, x, tab, s.a('taskAct' if n == s.focus else 'task'))
            s.zone(y, x, 1, len(tab), 'tab', n)
            x += len(tab) + 1
        if s.pend:
            s.put(y, x + 1, f' {len(s.pend)} queued ', s.a('clock'))
        right = f" {'admin' if ADMIN else 'read-only'} | {MODE} | {time.strftime('%H:%M')} "
        s.put(y, max(x, W - len(right) - 1), right, s.a('clock'))
        if DRY:
            s.put(y, max(x, W - len(right) - 12), ' DRY RUN ', s.a('fill_bad') or curses.A_REVERSE)

    def draw(s, paint=True, flush=True):
        sc = s.scr
        sc.erase()
        s.hit, s.sprites = [], []
        s.icons = mascotMode(s.mmode) == 'sixel'
        H, W = sc.getmaxyx()
        if H < 16 or W < 60:
            s.put(0, 0, 'window too small, Ame... need 60x16 (;_;)', s.a('pink'))
            sc.refresh()
            return
        for y in range(H - 1):
            o = (y * 11) % len(DESK)
            s.put(y, 0, ((DESK * (W // len(DESK) + 2))[o:o + W]), s.a('desk'))
        rects = s.layout(H, W)
        s.mrect = None
        for n in [n for n in s.WINS if n in rects and n != s.focus] + ([s.focus] if s.focus in rects else []):
            y, x, h, w = rects[n]
            title = s.TITLES[n] + (' [DRY RUN]' if n == 'tweaks' and DRY else '') + (f' - {len(s.pend)} queued' if n == 'tweaks' and s.pend else '')
            s.zone(y, x, h, w, 'focus', n)
            foot = s.FOOTS[n]
            if n == 'stats' and s.mascot.credit and mascotMode(s.mmode) != 'off':
                foot = 'art: ' + s.mascot.credit[0]
            inner = s.frame(y, x, h, w, title, n == s.focus, foot)
            s.zone(y, x + w - 3, 1, 3, 'close', n)
            getattr(s, 'draw' + n.capitalize())(*inner)
        s.drawTask(H, W)
        if not flush:
            return
        sc.refresh()
        if paint:
            s.paintMascot()

    def overlay(s, y, x, h, w):
        if s.dlgClr == (y, x, h, w):
            return
        s.dlgClr = (y, x, h, w)
        m = s.mrect
        if s.icons or m is None or (y < m[0] + m[3] and m[0] < y + h + 1 and x < m[1] + m[2] and m[1] < x + w + 1):
            s.scr.clearok(True)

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

    def icon(s, key, wc, hc):
        kind, obj = key
        ck = (kind, obj.name if kind == 'big' else obj, wc, hc)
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
            s.iconCache[ck] = sixel(img) if img else ''
        return s.iconCache[ck]

    def paintMascot(s, avoid=None):
        out = []
        for y, x, w, h, key in s.sprites:
            if not s.hits(avoid, y, x, h, w):
                data = s.icon(key, w, h)
                if data:
                    out.append(f'\x1b[{y + 1};{x + 1}H' + data)
        if s.mrect:
            y, x, w, h = s.mrect
            if not s.hits(avoid, y, x, h, w):
                try:
                    out.append(s.mascot.render(mascotMode(s.mmode), y, x, w, h))
                except Exception as e:
                    s.mrect = None
                    s.say('P-chan', f'mascot broke: {e} (;_;)', 'bad')
        if out:
            conWrite(''.join(out))

    def dialog(s, lines, title, buttons=('OK',), sel=0, prog=None, hl=-1, at=None, lineZones=False):
        s.draw(paint=False, flush=False)
        s.dhit = []
        H, W = s.scr.getmaxyx()
        w = min(W - 4, max(len(title) + 14, max((len(l) for l in lines), default=0) + 6, sum(len(b) + 6 for b in buttons) + 4, 30 if prog is not None else 0))
        h = min(H - 3, len(lines) + (2 if buttons else 0) + (2 if prog is not None else 0) + 4)
        y0, x0 = at if at else ((H - h) // 2, (W - w) // 2)
        s.overlay(y0, x0, h, w)
        iy, ix, ih, iw = s.frame(y0, x0, h, w, title, True)
        s.dhit.append((y0, x0, h, w, ('dialog',)))
        avail = ih - 2 - (2 if buttons else 0) - (2 if prog is not None else 0)
        shown = lines if len(lines) <= avail else lines[:max(0, avail - 1)] + [f'... and {len(lines) - avail + 1} more']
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
        s.scr.refresh()
        s.paintMascot((y0, x0, h + 1, w + 1))
        s.burst = 4

    def key(s):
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
        s.scr.timeout(3000)
        while True:
            s.dialog(lines, title, ('Yes', 'No'), sel)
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
            subprocess.Popen(['explorer.exe', href], creationflags=0x08000000)
            s.say('P-chan', f'opening {href}')
        except OSError as e:
            s.say('P-chan', f'cannot open {href}: {e}', 'bad')

    def wait(s, lines, title):
        s.scr.timeout(3000)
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
        s.busy(['scanning your windows...', 'Ame please wait (o_o)'])
        probe()
        pfnMap()
        s.realCache.clear()
        s.iconCache.clear()
        for t in s.tws:
            t.refresh()
        known = [t for t in s.tws if not t.action and t.state in (True, False)]
        s.say('P-chan', f'scanned {len(s.tws)} tweaks: {sum(1 for t in known if t.state is True)} applied, '
                      f'{sum(1 for t in known if t.state is False)} still needy')

    def apply(s):
        if not s.pend:
            s.say('P-chan', 'nothing queued. press Space on something first (-_-;)')
            return
        if not ADMIN and not DRY:
            s.wait(['I need admin rights for that, Ame (;_;)', 'Start me through pien.cmd, it elevates itself.'], 'no admin')
            return
        lst = sorted(s.pend.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
        if not s.confirmApply(lst):
            s.say('P-chan', 'ok... maybe later then')
            return
        s.say('Ame', f'apply {len(lst)} change(s)', 'cyan')
        ok = bad = 0
        reboot = False
        log = []
        for i, (t, w) in enumerate(lst, 1):
            s.workDialog(t, i, len(lst), ok, bad, log)
            try:
                note = doApply(t, w)
                s.say('P-chan', f"ok: {t.name}" + (f' ({note})' if note else ''), 'on')
                log.append(('on', f"ok    {'+' if w else '-'} {t.name}"))
                ok += 1
                reboot |= t.reboot or t.cat in ('Services', 'Security', 'Disk', 'Components')
            except Exception as e:
                s.say('P-chan', f'FAIL: {t.name}: {str(e)[:120]}', 'bad')
                log.append(('bad', f'FAIL  {t.name}: {str(e)[:80]}'))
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
        summary = f'{ok} ok, {bad} failed ' + ('pien (;_;)' if bad else '(^_^)') + (' [dry run: R shows the real state]' if DRY else '')
        s.say('P-chan', summary + (' - a reboot would make it all stick' if reboot else ''), 'bad' if bad else 'on')
        s.wait([summary] + (['a reboot would make it all stick, Ame'] if reboot else []), 'pien...' if bad else 'done')

    def confirmApply(s, lst):
        sel = 0
        s.scr.timeout(3000)
        ents = [(('+ ' if w else '- ') + t.name, 'on' if w else 'bad') for t, w in lst]
        nOn = sum(1 for _, w in lst if w)
        nRb = sum(1 for t, _ in lst if t.reboot or t.cat in ('Services', 'Security', 'Disk', 'Components'))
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
            s.overlay(y0, x0, h, w)
            iy, ix, ih, iw = s.frame(y0, x0, h, w, f"apply {len(lst)} change(s)?{' [DRY RUN]' if DRY else ''}", True)
            s.put(iy + 1, ix + 2, f'+{nOn} to apply', s.a('on'))
            s.put(iy + 1, ix + 18, f'-{len(lst) - nOn} to revert', s.a('bad' if len(lst) - nOn else 'dim'))
            s.put(iy + 1, ix + 36, f'{nRb} want a reboot', s.a('pend' if nRb else 'dim'))
            s.put(iy + 2, ix + 2, f'{nOne} of them are one-way, no undo' if nOne else 'everything here can be undone', s.a('bad' if nOne else 'dim'), iw - 4)
            hidden = 0
            for k, (e, col) in enumerate(ents):
                c, r = divmod(k, rows)
                if r >= shown:
                    hidden += 1
                    continue
                s.put(iy + 4 + r, ix + 2 + c * colw, e[:colw - 1], s.a(col))
            if hidden:
                s.put(iy + 4 + shown, ix + 2, f'... and {hidden} more', s.a('dim'))
            labs = ['[ Go! ]', '[ Cancel ]']
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                s.put(iy + ih - 2, bx, l, s.a('btnAct' if i == sel else 'btn'))
                s.dhit.append((iy + ih - 2, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.scr.refresh()
            s.paintMascot((y0, x0, h + 1, w + 1))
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
        threading.Thread(target=lambda: s.work.render(mode, *art), daemon=True).start()

    def workDialog(s, t, i, n, ok, bad, log):
        s.draw(paint=False, flush=False)
        s.dhit = []
        H, W = s.scr.getmaxyx()
        y0, x0, h, w, aw, art = s.workGeom(H, W)
        s.overlay(y0, x0, h, w)
        iy, ix, ih, iw = s.frame(y0, x0, h, w, f"pien.exe - working {min(i, n)}/{n}{' [DRY RUN]' if DRY else ''}", True,
                                 ('art: ' + s.work.credit[0]) if s.work.credit and mascotMode(s.mmode) != 'off' else '')
        for r in range(ih):
            s.put(iy + r, ix + aw + 3, '│', s.a('dark'))
        rx, rw = ix + aw + 5, iw - aw - 7
        y = iy + 1
        s.put(y, rx, 'P-chan is working on it...' if t else 'all done! (^_^)', s.a('pink'))
        y += 2
        if t:
            s.put(y, rx, t.name, s.a('cyan') | curses.A_BOLD, rw)
            s.put(y + 1, rx, f'[{t.cat}]', s.a('dim'), rw)
        y += 3
        pct = (i - 1) * 100 // n if t else 100
        s.bar(y, rx, pct, max(10, rw - 6), 'on')
        s.put(y, rx + max(10, rw - 6) + 1, f'{pct:3d}%', s.a('on'))
        y += 2
        s.put(y, rx, f'{ok} ok', s.a('on'))
        s.put(y, rx + 9, f'{bad} failed', s.a('bad' if bad else 'dim'))
        s.put(y, rx + 21, f'{n - i + (1 if t else 0)} left', s.a('dim'))
        y += 2
        room = iy + ih - 1 - y
        for k, (col, line) in enumerate(log[-room:] if room > 0 else []):
            s.put(y + k, rx, line, s.a(col), rw)
        s.scr.refresh()
        s.burst = 4
        mode = mascotMode(s.mmode)
        if mode != 'off':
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
            s.say('P-chan', f'{t.name}: not on this system')
        elif t.state is True:
            if t.off is None and not DRY:
                s.say('P-chan', f'{t.name}: one-way, I cannot undo that (;_;)', 'bad')
            else:
                s.pend[t] = False
        else:
            s.pend[t] = True

    def recommend(s, cats):
        n = 0
        for t in s.tws:
            if t.cat in cats and t.rec and not t.action and t.state is False and t not in s.pend:
                s.pend[t] = True
                n += 1
        s.say('P-chan', f'queued {n} recommended tweak(s)' + (' (^_^)' if n else ''))

    def selectAll(s, cats):
        ts = [t for t in s.tws if t.cat in cats and not t.action and t.state is False]
        if not ts:
            s.say('P-chan', 'nothing left to select here (^_^)')
        elif all(s.pend.get(t) is True for t in ts):
            for t in ts:
                s.pend.pop(t, None)
            s.say('P-chan', f'unselected {len(ts)} tweak(s)')
        else:
            for t in ts:
                s.pend[t] = True
            opt = sum(1 for t in ts if not t.rec)
            s.say('P-chan', f'selected {len(ts)} tweak(s)' + (f', {opt} of them optional - check before GO' if opt else ''), 'pend' if opt else 'text')

    def prompt(s, title, label, value=''):
        s.scr.timeout(3000)
        while True:
            s.dialog([label, '', '> ' + value + '_'], title, ('OK', 'Cancel'))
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
        s.scr.timeout(3000)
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
            s.overlay(y0, x0, h, w)
            iy, ix, ih, iw = s.frame(y0, x0, h, w, 'templates.exe', True, 'Enter load  S save  Del delete  Esc close')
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
            s.put(y, rx, f'+{nOn} to apply', s.a('on'))
            s.put(y, rx + 16, f'-{len(q) - nOn} to revert', s.a('bad' if len(q) - nOn else 'dim'))
            s.put(y, rx + 34, f'{nOne} one-way', s.a('bad' if nOne else 'dim'))
            y += 1
            s.put(y, rx, 'loading replaces the current queue' if s.pend else 'loading fills the queue, GO applies it', s.a('dim'), rw)
            y += 2
            room = iy + ih - 3 - y
            items = sorted(q.items(), key=lambda tw: (s.cats.index(tw[0].cat), tw[0].name))
            cols = max(1, rw // 30)
            for n, (t, wnt) in enumerate(items[:room * cols]):
                c, r = divmod(n, room)
                s.put(y + r, rx + c * 30, (('+ ' if wnt else '- ') + t.name)[:29], s.a('on' if wnt else 'bad'))
            if len(items) > room * cols:
                s.put(iy + ih - 3, rx, f'... and {len(items) - room * cols} more', s.a('dim'))
            if msg:
                s.put(iy + ih - 3, rx + rw // 2, msg[:rw // 2], s.a('pend'))
            labs = ['[ Load ]', '[ Save current ]', '[ Delete ]', '[ Close ]']
            bx = ix + (iw - sum(len(l) + 2 for l in labs) + 2) // 2
            for i, l in enumerate(labs):
                dis = i == 2 and 'file' not in tp
                s.put(iy + ih - 1, bx, l, s.a('dim') if dis else s.a('btnAct' if i == 0 else 'btn'))
                s.dhit.append((iy + ih - 1, bx, 1, len(l), ('btn', i)))
                bx += len(l) + 2
            s.scr.refresh()
            s.paintMascot((y0, x0, h + 1, w + 1))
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
                s.say('P-chan', f"template '{tp['name']}': {len(q)} change(s) queued" + (' - press GO when ready' if q else ', nothing to do (^_^)'), 'on')
                return
            if act == 'save':
                want = [tid(t) for t in s.tws if not t.action and ((t.state is True and s.pend.get(t) is not False) or s.pend.get(t) is True)]
                name = s.prompt('save template', f'{len(want)} tweak(s) will be in it. name:')
                if name:
                    save(name, want)
                    msg = f'saved "{name}"'
                    s.say('P-chan', f"template '{name}' saved ({len(want)} tweaks)", 'on')
            if act == 'del' and 'file' in tp and s.ask([f"delete template '{tp['name']}'?"], 'delete'):
                try:
                    os.remove(tp['file'])
                    msg = 'deleted'
                except OSError as e:
                    msg = f'delete failed: {e}'

    def help(s):
        s.wait(['Tab                      categories <-> tweaks', 'Up/Down, PgUp/PgDn       move',
                'Space                    queue toggle (+ on / - off)', 'Enter                    details',
                'A / Ctrl+A               select all in category (again: unselect)',
                'G / Ctrl+Enter / [GO!]   apply queue', 'U  clear queue          T  templates',
                'C  recommended in category', 'P  recommended everywhere', 'R  rescan system',
                'I  credits               Q  quit', '',
                'mouse: click selects, click [ ] or double-click toggles,',
                '       right-click details, wheel scrolls (pienChat too), "pien" opens the menu', '',
                '[x] applied  [ ] not applied  [~] not on system  [?] unknown  [>] action',
                'tags:  R reboot   ! one-way   * recommended'], 'help.txt')

    def details(s, t):
        H, W = s.scr.getmaxyx()
        s.wait(textwrap.wrap(t.desc, min(70, W - 10)) + ['', f'category: {t.cat}'], t.name)

    def credits(s):
        mail = 'shigotomail.png@gmail.com'
        paras = [f'Pienificator v{VERSION}', '',
                 'made by [Yuki](https://github.com/pchan-dc) / [moe](https://github.com/moe-takasaki)', '',
                 'Thanks to these artists for the in-app art:']
        for c in (m.credit for m in (s.mascot, s.work) if m.credit):
            url = next((l for l in c[1:] if LINK.fullmatch(l)), None)
            paras.append(f' - [{c[0]}]({url})' + '  '.join([''] + [l for l in c[1:] if l != url]) if url else ' - ' + '  '.join(c))
        if paras[-1].endswith(':'):
            paras.append(' - none yet, all art here is built-in')
        paras += ['', 'Huge thanks to WSS playground and everyone who made NSO - the game, its characters and art belong to them.',
                  'For everyone who loves that aesthetic as much as I do:',
                  'PLEASE HELP WSS MAKE MONEY FROM GAME NOT FROM WEIRDLY-MADE ANIME. '
                  '[BUY DAMN NSO GAME](https://store.steampowered.com/search/?term=NEEDY+STREAMER+OVERLOAD)', '',
                  'Thanks microslop coprorawtion for microslop icons (and a reason for this software to exist).', '',
                  f'Ideas, fixes or anything else - feel free to [mail me]({mail}) or use GitHub Issues / PRs.', '',
                  f'If you are an artist whose work is used in this software, [contact me to request removal]({mail}): '
                  'it will be removed from the cloud ASAP, and from computers where it was downloaded with the next app auto-update.']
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
        if not hasattr(s, 'cart'):
            s.cart = Mascot('credits')
            s.cart.whole, s.cart.cell = True, s.mascot.cell
        mode = mascotMode(s.mmode) if s.cart.found else 'off'
        off = 0
        s.scr.timeout(3000)
        try:
            while True:
                rect, (iy, ix, ih, iw) = s.bigBox('credits.txt', 'wheel/arrows scroll  click links  Esc close', 124)
                aw = (iw - 3) * 2 // 5 if mode != 'off' and iw >= 70 else 0
                if aw:
                    for r in range(ih):
                        s.put(iy + r, ix + aw + 1, '│', s.a('dark'))
                rx, rw = ix + aw + (3 if aw else 2), iw - aw - (5 if aw else 4)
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
                rows = ih - 2
                off = max(0, min(off, len(lines) - rows))
                for i, (disp, a, b, pre, spans) in enumerate(lines[off:off + rows]):
                    y, x0 = iy + 1 + i, rx + len(pre)
                    s.put(y, x0, disp[a:b], s.a('pink' if off + i == 0 else 'text'), rw - len(pre))
                    for sa, sb, url in spans:
                        lo, hi = max(sa, a), min(sb, b)
                        if lo < hi:
                            s.put(y, x0 + lo - a, disp[lo:hi], s.a('cyan') | curses.A_UNDERLINE, rw - len(pre) - (lo - a))
                            s.dhit.append((y, x0 + lo - a, 1, hi - lo, ('link', url)))
                if off:
                    s.put(iy, ix + iw - 4, '^^^', s.a('dim'))
                if off + rows < len(lines):
                    s.put(iy + ih - 1, ix + iw - 4, 'vvv', s.a('dim'))
                s.scr.refresh()
                if aw:
                    try:
                        conWrite(s.cart.render(mode, iy + 1, ix + 1, aw - 1, ih - 2))
                    except Exception as e:
                        mode = 'off'
                        s.say('P-chan', f'credits art broke: {e} (;_;)', 'bad')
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

    def wizard(s):
        cfg = loadCfg()
        if DRY or MODE != 'persistent' or cfg.get('wizard'):
            return
        want = [t for t in s.tws if t.cat == 'Pienify!' and t.state is False and s.ask([f'Add {t.name}?', t.desc], 'hi Ame (^_^)')]
        for t in want:
            try:
                doApply(t, True)
                s.say('P-chan', f'ok: {t.name}', 'on')
            except Exception as e:
                s.say('P-chan', f'FAIL: {t.name}: {e}', 'bad')
        for t in s.tws:
            if t.cat == 'Pienify!':
                t.refresh()
        cfg['wizard'] = True
        saveCfg(cfg)

    def askMaximize(s):
        if winState() in (None, 'max', 'full'):
            return
        sel = 0
        s.scr.timeout(500)
        while True:
            s.dialog(['Ame, this window is too small for me (;_;)', 'maximize it, I look much better big.'],
                     'pien.exe', ('Maximize it', 'Continue anyway'), sel)
            k = s.key()
            pick = None
            if k is None:
                if winState() in ('max', 'full'):
                    return
            elif k == curses.KEY_MOUSE:
                act = s.dlgClick()
                if act and act[0] == 'btn':
                    pick = act[1]
            elif k in (curses.KEY_LEFT, curses.KEY_RIGHT, '\t'):
                sel ^= 1
            elif k in ('\n', '\r', ' ', curses.KEY_ENTER):
                pick = sel
            elif k in ('m', 'M', 'ь', 'Ь', 'y', 'Y'):
                pick = 0
            elif k in ('\x1b', 'c', 'C', 'n', 'N'):
                pick = 1
            if pick == 0:
                maximize()
                s.scr.timeout(100)
                for _ in range(15):
                    if s.key() == curses.KEY_RESIZE:
                        break
                return
            if pick == 1:
                return

    def loop(s):
        s.askMaximize()
        s.rescan()
        s.warmWork()
        s.wizard()
        if not ADMIN and not DRY:
            s.wait(['I am running without admin rights.', 'Looking is fine, changing things is not.'], 'read-only')
        while True:
            s.dlgClr = None
            if icons.VERSION[0] != s.iconVer:
                s.iconVer = icons.VERSION[0]
                s.realCache = {k: v for k, v in s.realCache.items() if v}
                s.iconCache = {k: v for k, v in s.iconCache.items() if k[0] != 'big'}
            s.draw()
            s.scr.timeout(250 if s.burst or icons.BUSY[0] else 3000)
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
                elif r == 'quit' and (not s.pend or s.ask([f'{len(s.pend)} change(s) not applied.', 'you are just going to leave me like this?? (;_;)'], 'quit?')):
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
                s.recommend(s.cats)
            elif k in ('u', 'U', 'г', 'Г'):
                s.pend.clear()
                s.say('P-chan', 'queue cleared')
            elif k in ('r', 'R', 'к', 'К'):
                s.rescan()
            elif k == '?':
                s.help()
            elif k in ('i', 'I', 'ш', 'Ш'):
                s.credits()
            elif k in ('q', 'Q', 'й', 'Й', '\x1b'):
                if not s.pend or s.ask([f'{len(s.pend)} change(s) not applied.', 'you are just going to leave me like this?? (;_;)'], 'quit?'):
                    return

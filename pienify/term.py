import ctypes, curses, msvcrt, re, sys, time
from ctypes import wintypes


def vtOn():
    k = ctypes.windll.kernel32
    h = k.GetStdHandle(-11)
    m = wintypes.DWORD()
    if k.GetConsoleMode(h, ctypes.byref(m)):
        k.SetConsoleMode(h, m.value | 0x5)


def conWrite(txt):
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.WriteConsoleW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateFileW('CONOUT$', 0xC0000000, 3, None, 3, 0, None)
    if not h or h == ctypes.c_void_p(-1).value:
        raise OSError('cannot open CONOUT$')
    try:
        m = wintypes.DWORD()
        if k.GetConsoleMode(h, ctypes.byref(m)):
            k.SetConsoleMode(h, m.value | 0x5)
        n = wintypes.DWORD()
        for i in range(0, len(txt), 8000):
            part = txt[i:i + 8000]
            k.WriteConsoleW(h, part, len(part), ctypes.byref(n), None)
    finally:
        k.CloseHandle(h)


def termQuery(seq, end, timeout=0.4):
    try:
        vtOn()
        while msvcrt.kbhit():
            msvcrt.getwch()
        sys.stdout.write(seq)
        sys.stdout.flush()
        buf, t0 = '', time.time()
        while time.time() - t0 < timeout:
            if msvcrt.kbhit():
                c = msvcrt.getwch()
                buf += c
                if c == end:
                    break
            else:
                time.sleep(0.005)
        time.sleep(0.02)
        while msvcrt.kbhit():
            msvcrt.getwch()
        return buf
    except Exception:
        return ''


def cellPx():
    r = re.search(r'6;(\d+);(\d+)t', termQuery('\x1b[16t', 't'))
    if r and int(r.group(1)) > 0 and int(r.group(2)) > 0:
        return int(r.group(2)), int(r.group(1))
    return 8, 16


def detectSixel():
    r = re.search(r'\?([\d;]+)c', termQuery('\x1b[c', 'c'))
    return bool(r) and '4' in r.group(1).split(';')


SIXEL = False


def termHwnd():
    k, u = ctypes.windll.kernel32, ctypes.windll.user32
    k.GetConsoleWindow.restype = wintypes.HWND
    u.GetAncestor.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    c = k.GetConsoleWindow()
    return (u.GetAncestor(c, 3) or c) if c else None


def winState():
    h = termHwnd()
    if not h:
        return None
    u = ctypes.windll.user32
    u.IsZoomed.argtypes = [wintypes.HWND]
    if u.IsZoomed(h):
        return 'max'

    class MI(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]

    r, mi = wintypes.RECT(), MI()
    mi.cbSize = ctypes.sizeof(MI)
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.MonitorFromWindow.restype = wintypes.HANDLE
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MI)]
    if u.GetWindowRect(h, ctypes.byref(r)) and u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi)):
        m = mi.rcMonitor
        if (r.left, r.top, r.right, r.bottom) == (m.left, m.top, m.right, m.bottom):
            return 'full'
    return 'normal'


def maximize():
    h = termHwnd()
    if h:
        ctypes.windll.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        ctypes.windll.user32.ShowWindow(h, 3)


def mascotMode(m):
    return ('sixel' if SIXEL else 'blocks') if m == 'auto' else m


def isGo(k):
    if k in ('g', 'G', 'п', 'П'):
        return True
    if isinstance(k, int):
        try:
            return curses.keyname(k) in (b'CTL_ENTER', b'CTL_PADENTER')
        except (ValueError, curses.error):
            return False
    return False


PAL = ['1a1025', 'e0457b', '6fdcb0', 'ffb86c', '7b6cd9', 'ff79c6', '8be9fd', 'e6dcf0',
       '6b5a80', 'ff5c8a', 'a6ffcf', 'ffe08a', '3a2d4d', 'ffb3e6', 'b8f4ff', 'fff5fb']


def paletteOsc():
    return (''.join(f'\x1b]4;{i};rgb:{c[0:2]}/{c[2:4]}/{c[4:6]}\x1b\\' for i, c in enumerate(PAL))
            + '\x1b]10;rgb:f3/e6/ff\x1b\\\x1b]11;rgb:1a/10/25\x1b\\')


def applyPalette():
    try:
        if curses.can_change_color() and curses.COLORS >= 16:
            ansi = [curses.COLOR_BLACK, curses.COLOR_RED, curses.COLOR_GREEN, curses.COLOR_YELLOW,
                    curses.COLOR_BLUE, curses.COLOR_MAGENTA, curses.COLOR_CYAN, curses.COLOR_WHITE]
            for i, c in enumerate(PAL):
                curses.init_color(ansi[i % 8] + 8 * (i // 8), *(int(c[j:j + 2], 16) * 1000 // 255 for j in (0, 2, 4)))
    except curses.error:
        pass
    try:
        conWrite(paletteOsc())
    except OSError:
        pass

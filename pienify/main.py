import curses, os, sys
from .config import ADMIN, MODE
from .images import builtinCatWork
from .mascot import Mascot
from .sysutil import probe
from . import term
from .tweaks import NA, build
from .ui import UI


def listMode(tws):
    probe()
    for t in tws:
        t.refresh()
    g = {True: 'x', False: ' ', NA: '~', None: '?'}
    for t in tws:
        print(f"{t.cat[:16]:16} [{'>' if t.action else g.get(t.state, '?')}] {'*' if t.rec else ' '} {t.name}")
    print(f'\n{len(tws)} tweaks, admin={ADMIN}, mode={MODE}')


def main():
    tws = build()
    if '--list' in sys.argv:
        listMode(tws)
        return
    os.environ.setdefault('ESCDELAY', '25')
    mascot = Mascot()
    work = Mascot('mascot-work', builtinCatWork, 'built-in busy P-chan cat')
    term.SIXEL = term.detectSixel()
    mascot.cell = work.cell = term.cellPx()
    try:
        curses.wrapper(lambda scr: UI(scr, tws, mascot, work).loop())
    except KeyboardInterrupt:
        pass

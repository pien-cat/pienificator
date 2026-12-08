import re, struct, zlib
from .sysutil import psOk, q


def pngLoad(path):
    with open(path, 'rb') as f:
        d = f.read()
    if d[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG')
    i, idat, plte, trns, ihdr = 8, [], None, None, None
    while i + 8 <= len(d):
        n, typ = struct.unpack('>I4s', d[i:i + 8])
        body = d[i + 8:i + 8 + n]
        i += 12 + n
        if typ == b'IHDR':
            ihdr = struct.unpack('>IIBBBBB', body)
        elif typ == b'PLTE':
            plte = [tuple(body[j:j + 3]) for j in range(0, n, 3)]
        elif typ == b'tRNS':
            trns = body
        elif typ == b'IDAT':
            idat.append(body)
        elif typ == b'IEND':
            break
    w, h, bd, ct, _, _, il = ihdr
    if il:
        raise ValueError('interlaced PNG not supported')
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    bpp = max(1, ch * bd // 8)
    stride = (w * ch * bd + 7) // 8
    raw = zlib.decompress(b''.join(idat))
    prev, p, rows = bytearray(stride), 0, []
    for _ in range(h):
        ft, line = raw[p], bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if ft == 1:
                line[x] = (line[x] + a) & 255
            elif ft == 2:
                line[x] = (line[x] + b) & 255
            elif ft == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    m = (1 << bd) - 1 if bd < 8 else 255
    px = []
    for line in rows:
        if bd == 8:
            sm = line
        elif bd == 16:
            sm = line[::2]
        else:
            sm = [(byte >> sh) & m for byte in line for sh in range(8 - bd, -1, -bd)]
        for x in range(w):
            if ct == 3:
                k = sm[x]
                r, g, b = plte[k]
                a = trns[k] if trns and k < len(trns) else 255
            elif ct == 2:
                r, g, b, a = sm[3 * x], sm[3 * x + 1], sm[3 * x + 2], 255
            elif ct == 6:
                r, g, b, a = sm[4 * x], sm[4 * x + 1], sm[4 * x + 2], sm[4 * x + 3]
            elif ct == 0:
                r = g = b = sm[x] * 255 // m
                a = 255
            else:
                r = g = b = sm[2 * x]
                a = sm[2 * x + 1]
            px.append((r, g, b, a))
    return w, h, px


CAT = ['..k..........k..', '.kpk........kpk.', '.kppk......kppk.', '.kwwwkkkkkkwwwk.', 'kwwwwwwwwwwwwwwk', 'kwwbbbwwwwbbbwwk',
       'kwbbhbbwwbbhbbwk', 'kwbbbbbwwbbbbbwk', 'kwcbbbcwwcbbbcwk', 'kwpcwwwkkwwwcpwk', 'kwppwwwmmwwwppwk', 'kwcwwwwwwwwwwcwk',
       '.kcwwwwwwwwwwck.', '..kwwwwwwwwwwk..', '...kkkkkkkkkk...', '................']


CATPAL = {'.': (0, 0, 0, 0), 'k': (42, 24, 56, 255), 'w': (255, 245, 251, 255), 'p': (255, 179, 230, 255), 'm': (255, 121, 198, 255),
          'b': (58, 37, 80, 255), 'h': (255, 255, 255, 255), 'c': (139, 233, 253, 255)}


CATWORK = ['..k..........k..', '.kpk........kpk.', '.kppk......kppk.', '.kwwwkkkkkkwwwk.', 'kwwwwwwwwwwwwcwk', 'kwbwwwwwwwwwwbck',
           'kwwbbwwwwwwbbwwk', 'kwbwwwwwwwwwwbwk', 'kwwwwwwwwwwwwwwk', 'kwpwwwwkkwwwwpwk', 'kwppwwwmmwwwppwk', 'kwwwwwwwwwwwwwwk',
           '.kwwwwwwwwwwwwk.', '..kwwwwwwwwwwk..', '...kkkkkkkkkk...', '................']


ICONPAL = dict(CATPAL, y=(255, 224, 138, 255), g=(166, 255, 207, 255), r=(255, 92, 138, 255), l=(180, 167, 255, 255))
ICONS = {
    'Apps': ['..........', '.mmm..ccc.', '.mmm..ccc.', '.mmm..ccc.', '..........', '.yyy..ggg.', '.yyy..ggg.', '.yyy..ggg.', '..........', '..........'],
    'Copilot & AI': ['....l.....', '....l.....', '...lll....', '..lllll...', 'lllllllll.', '..lllll...', '...lll....', '....l...w.', '....l..www', '........w.'],
    'Telemetry': ['..........', '..........', '...llll...', '.llwwwwll.', 'lwwwmmwwwl', 'lwwwmmwwwl', '.llwwwwll.', '...llll...', '..........', '..........'],
    'Ads & nags': ['....y.....', '...yyy....', '..yyyyy...', '..yyyyy...', '..yyyyy...', '.yyyyyyy..', 'yyyyyyyyy.', '..........', '....m.....', '..........'],
    'Search': ['..wwww....', '.w....w...', 'w..cc..w..', 'w.c....w..', 'w......w..', '.w....w...', '..wwwwmm..', '.......mm.', '........mm', '..........'],
    'Shell 10-style': ['..........', '.wwwwwwww.', '.wmmmmmmw.', '.wwwwwwww.', '.w......w.', '.w......w.', '.w......w.', '.wwwwwwww.', '..........', '..........'],
    'Edge': ['...cccc...', '.cc.cc.cc.', 'c..c..c..c', 'cccccccccc', 'c..c..c..c', 'c..c..c..c', 'cccccccccc', 'c..c..c..c', '.cc.cc.cc.', '...cccc...'],
    'Updates': ['....g.....', '....g.....', '....g.....', '..g.g.g...', '...ggg....', '....g.....', '..........', 'gg......gg', 'gggggggggg', '..........'],
    'Services': ['....yy....', '.y.yyyy.y.', '..yyyyyy..', '.yyy..yyy.', 'yyy....yyy', 'yyy....yyy', '.yyy..yyy.', '..yyyyyy..', '.y.yyyy.y.', '....yy....'],
    'Security': ['.llllllll.', '.l......l.', '.l....g.l.', '.l...g..l.', '.lg.g...l.', '.l.g....l.', '..l....l..', '...l..l...', '....ll....', '..........'],
    'Disk': ['..........', '..........', '.wwwwwwww.', '.w......w.', '.w......w.', '.wwwwwwww.', '.w....g.w.', '.wwwwwwww.', '..........', '..........'],
    'Components': ['..........', '..yyyyyy..', '.yyyyyyyy.', 'yyyyyyyyyy', 'y...ww...y', 'y...ww...y', 'y........y', 'yyyyyyyyyy', '..........', '..........'],
    'Misc': ['..........', '..........', '..........', '..........', '.mm.cc.yy.', '.mm.cc.yy.', '..........', '..........', '..........', '..........'],
    'Pienify!': ['.w......w.', '.ww....ww.', '.wwwwwwww.', 'wwbwwwwbww', 'wbbwwwwbbw', 'wcwwwwwwcw', 'wcwwmmwwcw', '.wwwwwwww.', '..wwwwww..', '..........'],
}


def shade(img, k=0.25, bg=(26, 16, 37)):
    w, h, px = img
    return w, h, [(int(bg[0] + (r - bg[0]) * k), int(bg[1] + (g - bg[1]) * k), int(bg[2] + (b - bg[2]) * k), a) for r, g, b, a in px]


def onBg(img, W, H, bg=(26, 16, 37)):
    w, h, px = img
    out = [bg + (255,)] * (W * H)
    ox, oy = (W - w) // 2, (H - h) // 2
    for y in range(max(0, -oy), min(h, H - oy)):
        for x in range(max(0, -ox), min(w, W - ox)):
            r, g, b, a = px[y * w + x]
            if a:
                out[(oy + y) * W + ox + x] = ((r * a + bg[0] * (255 - a)) // 255, (g * a + bg[1] * (255 - a)) // 255, (b * a + bg[2] * (255 - a)) // 255, 255)
    return W, H, out


def iconBase(cat):
    rows = ICONS.get(cat)
    if not rows:
        return None
    return len(rows[0]), len(rows), [ICONPAL[c] for row in rows for c in row]


def scaleNearest(img, k):
    if not img:
        return None
    w, h, px = img
    return w * k, h * k, [px[(y // k) * w + x // k] for y in range(h * k) for x in range(w * k)]


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def pngSave(path, img):
    w, h, px = img
    raw = b''.join(b'\x00' + bytes(v for p in px[y * w:(y + 1) * w] for v in p) for y in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)

    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def builtinCatWork():
    return len(CATWORK[0]), len(CATWORK), [CATPAL[c] for row in CATWORK for c in row]


def builtinCat():
    return len(CAT[0]), len(CAT), [CATPAL[c] for row in CAT for c in row]


def fit(img, tw, th):
    w, h, px = img
    k = min(tw / w, th / h)
    k = int(k) if k >= 1 else 1 / -(-1 // k)
    nw, nh = max(1, int(w * k)), max(1, int(h * k))
    return nw, nh, [px[min(h - 1, int(y / k)) * w + min(w - 1, int(x / k))] for y in range(nh) for x in range(nw)]


def blocks(img, row, col):
    w, h, px = img
    out = []
    for cy in range(0, h, 2):
        out.append(f'\x1b[{row + cy // 2};{col}H')
        for x in range(w):
            t = px[cy * w + x]
            b = px[(cy + 1) * w + x] if cy + 1 < h else (0, 0, 0, 0)
            if t[3] > 127 and b[3] > 127:
                out.append(f'\x1b[38;2;{t[0]};{t[1]};{t[2]};48;2;{b[0]};{b[1]};{b[2]}m▀')
            elif t[3] > 127:
                out.append(f'\x1b[49;38;2;{t[0]};{t[1]};{t[2]}m▀')
            elif b[3] > 127:
                out.append(f'\x1b[49;38;2;{b[0]};{b[1]};{b[2]}m▄')
            else:
                out.append('\x1b[0m\x1b[1C')
    out.append('\x1b[0m')
    return ''.join(out)


def sixel(img):
    w, h, px = img
    uniq = {p[:3] for p in px if p[3] > 127}
    qz = lambda c: c
    if len(uniq) > 255:
        for n in (32, 24, 16, 12, 10, 8, 6):
            lv = [round(v * (n - 1) / 255) * 255 // (n - 1) for v in range(256)]
            qz = lambda c, lv=lv: (lv[c[0]], lv[c[1]], lv[c[2]])
            if len({qz(c) for c in uniq}) <= 255:
                break
    pal, idx = {}, []
    for p in px:
        idx.append(pal.setdefault(qz(p[:3]), len(pal)) if p[3] > 127 else -1)
    out = ['\x1bP0;1;0q', f'"1;1;{w};{h}']
    out += [f'#{i};2;{c[0] * 100 // 255};{c[1] * 100 // 255};{c[2] * 100 // 255}' for c, i in pal.items()]
    for y0 in range(0, h, 6):
        band = {}
        for dy in range(min(6, h - y0)):
            base = (y0 + dy) * w
            for x in range(w):
                i = idx[base + x]
                if i >= 0:
                    band.setdefault(i, [0] * w)[x] |= 1 << dy
        for n, (i, bits) in enumerate(band.items()):
            out.append(('$' if n else '') + f'#{i}')
            rc, rn = '', 0
            for v in bits + [-1]:
                c = chr(63 + v) if v >= 0 else ''
                if c == rc:
                    rn += 1
                    continue
                if rn:
                    out.append(f'!{rn}{rc}' if rn > 3 else rc * rn)
                rc, rn = c, 1
        out.append('-')
    out.append('\x1b\\')
    return ''.join(out)


def cover(img, tw, th):
    w, h, px = img
    if w / h > tw / th:
        cw, ch, cx = h * tw / th, h, (w - h * tw / th) / 2
    else:
        cw, ch, cx = w, w * th / tw, 0
    sx, sy = cw / tw, ch / th
    out = []
    for oy in range(th):
        y0 = int(oy * sy)
        y1 = min(h, max(y0 + 1, int((oy + 1) * sy)))
        for ox in range(tw):
            x0 = int(cx + ox * sx)
            x1 = min(w, max(x0 + 1, int(cx + (ox + 1) * sx)))
            r = g = b = a = n = 0
            for yy in range(y0, y1):
                row = yy * w
                for p in px[row + x0:row + x1]:
                    r += p[0] * p[3]
                    g += p[1] * p[3]
                    b += p[2] * p[3]
                    a += p[3]
                    n += 1
            out.append((r // a, g // a, b // a, a // n) if a else (0, 0, 0, 0))
    return tw, th, out


def keyBg(img, tol=24, uni=0.8):
    w, h, px = img
    n = w * h
    edge = list(range(w)) + list(range(n - w, n)) + list(range(0, n, w)) + list(range(w - 1, n, w))
    border = [px[i] for i in edge if px[i][3] > 127]
    if len(border) < len(edge) // 2:
        return None
    bg = tuple(sorted(p[c] for p in border)[len(border) // 2] for c in range(3))
    dist = [max(abs(p[0] - bg[0]), abs(p[1] - bg[1]), abs(p[2] - bg[2])) if p[3] > 127 else 0 for p in px]
    if sum(1 for i in edge if px[i][3] > 127 and dist[i] <= tol * 2) < uni * len(border):
        return None
    w2, h2 = (w + 1) // 2, (h + 1) // 2
    n2 = w2 * h2
    bar = bytearray(n2)
    for y in range(h):
        r, r2 = y * w, (y >> 1) * w2
        for x in range(w):
            if dist[r + x] > tol:
                bar[r2 + (x >> 1)] = 1
    thick = bytearray(bar)
    for i in range(n2):
        if bar[i]:
            x = i % w2
            if x:
                thick[i - 1] = 1
            if x < w2 - 1:
                thick[i + 1] = 1
            if i >= w2:
                thick[i - w2] = 1
            if i + w2 < n2:
                thick[i + w2] = 1
    fill = bytearray(n2)
    stack = [i for i in set(list(range(w2)) + list(range(n2 - w2, n2)) + list(range(0, n2, w2)) + list(range(w2 - 1, n2, w2))) if not thick[i]]
    for i in stack:
        fill[i] = 1
    while stack:
        i = stack.pop()
        x = i % w2
        for j in (i - 1 if x else -1, i + 1 if x < w2 - 1 else -1, i - w2, i + w2):
            if 0 <= j < n2 and not fill[j] and not thick[j]:
                fill[j] = 1
                stack.append(j)
    out = list(px)
    clear = bytearray(n)
    for y in range(h):
        r, r2 = y * w, (y >> 1) * w2
        for x in range(w):
            i = r + x
            if fill[r2 + (x >> 1)] and dist[i] <= tol * 2:
                clear[i] = 1
                out[i] = (0, 0, 0, 0)
    front = [i for i in range(n) if clear[i]]
    for _ in range(3):
        nxt = []
        for i in front:
            x = i % w
            for j in (i - 1 if x else -1, i + 1 if x < w - 1 else -1, i - w, i + w):
                if 0 <= j < n and not clear[j] and dist[j] <= tol:
                    clear[j] = 1
                    out[j] = (0, 0, 0, 0)
                    nxt.append(j)
        front = nxt
    for i in range(n):
        if not clear[i] and dist[i] < tol * 3:
            x = i % w
            if any(0 <= j < n and clear[j] for j in (i - 1 if x else -1, i + 1 if x < w - 1 else -1, i - w, i + w)):
                p = out[i]
                out[i] = (p[0], p[1], p[2], min(p[3], max(0, dist[i] - tol) * 255 // (tol * 2)))
    return w, h, out


def toPng(src, dst):
    psOk("Add-Type -AssemblyName PresentationCore\n"
         f"$d=[Windows.Media.Imaging.BitmapDecoder]::Create((New-Object Uri({q(src)})),'None','OnLoad')\n"
         "$f=[Windows.Media.Imaging.FormatConvertedBitmap]::new($d.Frames[0],[Windows.Media.PixelFormats]::Bgra32,$null,0)\n"
         "$e=New-Object Windows.Media.Imaging.PngBitmapEncoder\n$e.Interlace='Off'\n"
         "$e.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($f))\n"
         f"$s=[IO.File]::Create({q(dst)})\ntry {{ $e.Save($s) }} finally {{ $s.Close() }}", 120)

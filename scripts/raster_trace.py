# -*- coding: utf-8 -*-
"""raster_trace.py - Engine A: bitmap -> native layered .ai vector paths.

Pipeline: load -> (optional downscale) -> color quantization -> per-color
boundary tracing (directed, interior-on-left) -> Douglas-Peucker simplify
-> shapes grouped per color layer -> ai_kit.emit_jsx -> .ai

Design notes (see references/pitfalls.md):
- Quantized color regions PARTITION the image, so per-color layers can be
  stacked in any z-order. Only OUTER boundaries are emitted as filled
  shapes; hole boundaries are skipped - holes are exactly other colors'
  regions, which those colors' own outer loops paint. This avoids
  compound paths entirely.
- Outer loops have NEGATIVE shoelace signed area under the
  interior-on-left convention (verified by derivation + test).
- Hairline same-color stroke closes subpixel seams left by independent
  simplification of adjacent boundaries.
- OCR is optional: if pytesseract + tesseract binary exist, recognized
  words are emitted as an extra editable-text layer ON TOP of the traced
  art (underlying glyph outlines remain; user may delete them).
"""
import math
import numpy as np
from PIL import Image

MAX_DIM_DEFAULT = 900          # trace at reduced resolution for speed
MAX_TOTAL_POINTS = 40000       # hard guard against pathological output
DP_TOLERANCE_DEFAULT = 1.6     # Douglas-Peucker tolerance (trace px)


# ---------------- image loading & quantization ----------------

def load_array(path, max_dim=MAX_DIM_DEFAULT):
    """-> (rgba uint8 array, scale) where scale = trace_px / original_px."""
    img = Image.open(path)
    if getattr(img, 'n_frames', 1) > 1:      # multi-frame: first frame
        img.seek(0)
    img = img.convert('RGBA')
    w, h = img.size
    scale = min(1.0, max_dim / max(w, h))
    if scale < 1.0:
        img = img.resize((max(1, int(w*scale)), max(1, int(h*scale))),
                         Image.LANCZOS)
    return np.asarray(img).astype(np.uint8), (img.width / w, img.height / h)


def quantize(arr, n_colors):
    """-> (colors list[(r,g,b)], index map int array).
    Index -1 marks transparent pixels (never emitted)."""
    rgb = arr[..., :3]
    alpha = arr[..., 3]
    img = Image.fromarray(rgb)
    n = max(2, min(n_colors, 64))
    q = img.quantize(n, method=Image.MEDIANCUT)
    pal = q.getpalette() or []
    if isinstance(pal, (bytes, bytearray)):  # Pillow>=10 可能返回 bytes
        pal = list(pal)
    # 调色板可能短于 n*3（原图颜色数不足时）——缺的补黑，避免索引越界
    colors = []
    for i in range(n):
        if i * 3 + 2 < len(pal):
            colors.append((pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2]))
        else:
            colors.append((0, 0, 0))
    idx = np.asarray(q).astype(np.int16)
    trans = None
    if arr.shape[-1] == 4:
        trans = alpha < 128
        if trans.any():
            idx = idx.copy()
            idx[trans] = -1
    # drop unused palette entries
    used = sorted(set(int(v) for v in np.unique(idx) if v >= 0))
    remap = {old: new for new, old in enumerate(used)}
    colors = [colors[old] for old in used]
    idx2 = np.full(idx.shape, -1, dtype=np.int16)
    for old, new in remap.items():
        idx2[idx == old] = new
    return colors, idx2


# ---------------- boundary tracing ----------------

def _boundary_segments(mask):
    """Directed unit segments along mask boundary, interior kept on the
    LEFT of the walking direction. Returns dict start->{end: count}."""
    h, w = mask.shape
    m = np.zeros((h+2, w+2), dtype=bool)
    m[1:-1, 1:-1] = mask
    segs = {}
    # horizontal boundaries between rows y and y+1 (grid line at y+1)
    dv = m[:-1] != m[1:]           # shape (h+1, w)
    ys, xs = np.nonzero(dv)
    mask_above = m[:-1][ys, xs]
    for k in range(len(ys)):
        x, y = int(xs[k]), int(ys[k])
        if mask_above[k]:          # interior north -> walk east
            a, b = (x, y+1), (x+1, y+1)
        else:                      # interior south -> walk west
            a, b = (x+1, y+1), (x, y+1)
        segs.setdefault(a, []).append(b)
    # vertical boundaries between cols x and x+1 (grid line at x+1)
    dh = m[:, :-1] != m[:, 1:]     # shape (h, w+1)
    ys, xs = np.nonzero(dh)
    mask_left = m[ys, xs]
    for k in range(len(ys)):
        x, y = int(xs[k]), int(ys[k])
        if mask_left[k]:           # interior west -> walk north
            a, b = (x+1, y+1), (x+1, y)
        else:                      # interior east -> walk south
            a, b = (x+1, y), (x+1, y+1)
        segs.setdefault(a, []).append(b)
    return segs


def _chain_loops(segs):
    """Chain directed segments into closed loops (consumes segs)."""
    loops = []
    while segs:
        start = next(iter(segs))
        loop = [start]
        cur = start
        while True:
            ends = segs.get(cur)
            if not ends:
                break              # defensive: shouldn't happen on closed masks
            nxt = ends.pop()
            if not ends:
                del segs[cur]
            if nxt == start:
                break
            loop.append(nxt)
            cur = nxt
        loops.append(loop)
    return loops


def _signed_area(loop):
    s = 0.0
    n = len(loop)
    for i in range(n):
        x1, y1 = loop[i]
        x2, y2 = loop[(i+1) % n]
        s += x1*y2 - x2*y1
    return s / 2.0


def _simplify(pts, tol):
    """Douglas-Peucker on a closed loop (endpoints excluded from collapse)."""
    if len(pts) < 3:
        return pts
    def dp(seq):
        if len(seq) < 3:
            return seq
        (ax, ay), (bx, by) = seq[0], seq[-1]
        dx, dy = bx-ax, by-ay
        ln = math.hypot(dx, dy) or 1e-9
        dmax, imax = -1.0, -1
        for i in range(1, len(seq)-1):
            px, py = seq[i]
            d = abs(dy*(px-ax) - dx*(py-ay)) / ln
            if d > dmax:
                dmax, imax = d, i
        if dmax > tol:
            left = dp(seq[:imax+1])
            right = dp(seq[imax:])
            return left[:-1] + right
        return [seq[0], seq[-1]]
    # anchor at two far-apart points to keep closed-loop DP stable
    n = len(pts)
    mid = n // 2
    half1 = dp(pts[:mid+1])
    half2 = dp(pts[mid:] + [pts[0]])
    out = half1[:-1] + half2[:-1]
    return out if len(out) >= 3 else pts


def trace_mask(mask, tol):
    """-> (outer_loops, all_loops_count). Outer = signed area < 0."""
    segs = _boundary_segments(mask)
    if not segs:
        return [], 0
    loops = _chain_loops(segs)
    outer = []
    for lp in loops:
        if len(lp) < 4:
            continue
        if _signed_area(lp) < 0:            # outer under our convention
            simp = _simplify(lp, tol)
            if len(simp) >= 3:
                outer.append(simp)
    return outer, len(loops)


# ---------------- OCR (optional) ----------------

_TESSERACT_CANDIDATES = [
    r'C:\Program Files\Tesseract-OCR\tesseract.exe',
    r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe',
]


def _resolve_tesseract():
    """Locate tesseract.exe: env TESSERACT_CMD -> known paths -> PATH."""
    import os
    import shutil
    env = os.environ.get('TESSERACT_CMD')
    if env and os.path.isfile(env):
        return env
    for p in _TESSERACT_CANDIDATES:
        if os.path.isfile(p):
            return p
    found = shutil.which('tesseract')
    if found:
        return found
    return None


def ocr_words(arr, lang='chi_sim+eng', min_conf=40):
    """Recognize words -> [{'t','x','y','w','h'}] in trace coords, or []."""
    try:
        import pytesseract
    except ImportError:
        return []
    exe = _resolve_tesseract()
    if not exe:
        return []
    pytesseract.pytesseract.tesseract_cmd = exe
    try:
        from pytesseract import Output
        rgb = Image.fromarray(arr[..., :3])
        data = pytesseract.image_to_data(rgb, lang=lang,
                                         output_type=Output.DICT)
    except Exception:
        return []
    words = []
    for i in range(len(data['text'])):
        t = (data['text'][i] or '').strip()
        try:
            conf = float(data['conf'][i])
        except (TypeError, ValueError):
            conf = -1
        if t and conf >= min_conf:
            words.append({'t': t,
                          'x': float(data['left'][i]),
                          'y': float(data['top'][i]),
                          'w': float(data['width'][i]),
                          'h': float(data['height'][i])})
    return words


# ---------------- main entry ----------------

def _dilate(mask, it=1):
    """4-neighbour binary dilation without scipy."""
    m = mask.copy()
    for _ in range(it):
        m = m | np.roll(m, 1, 0) | np.roll(m, -1, 0) | \
            np.roll(m, 1, 1) | np.roll(m, -1, 1)
    return m


def _group_lines(words):
    """Group word boxes into visual lines (y-center overlap).

    Returns list of lines: [{'words':[...], 'bottom':px, 'h':median_h}]
    words within a line keep left-to-right order.
    """
    ws = sorted(words, key=lambda w: w['y'] + w['h'] / 2.0)
    lines = []
    for w in ws:
        cy = w['y'] + w['h'] / 2.0
        placed = False
        for ln in lines:
            lcy = ln['y'] + ln['h'] / 2.0
            if abs(cy - lcy) < 0.6 * max(ln['h'], w['h']):
                ln['words'].append(w)
                hs = [x['h'] for x in ln['words']]
                ln['h'] = float(np.median(hs))
                ln['y'] = min(x['y'] for x in ln['words'])
                ln['bottom'] = max(x['y'] + x['h'] for x in ln['words'])
                placed = True
                break
        if not placed:
            lines.append({'words': [w], 'y': w['y'], 'h': w['h'],
                          'bottom': w['y'] + w['h']})
    for ln in lines:
        ln['words'].sort(key=lambda w: w['x'])
    lines.sort(key=lambda l: l['y'])
    return lines


def _word_excl_mask(arr, words, pad=10):
    """Build exclusion mask + per-word colors.

    For each OCR word box: background = most common perimeter color;
    text color = most common color among pixels clearly differing from bg.
    Returns (bool mask same shape as arr[..,0], {'word': hexcolor}).
    """
    from collections import Counter
    th, tw = arr.shape[0], arr.shape[1]
    excl = np.zeros((th, tw), dtype=bool)
    wcol = {}
    for w_ in words:
        x0 = max(0, int(w_['x']) - pad); x1 = min(tw, int(w_['x'] + w_['w']) + pad)
        # CJK glyph tops often rise above the OCR box -> extra top margin
        y0 = max(0, int(w_['y']) - pad * 2)
        y1 = min(th, int(w_['y'] + w_['h']) + pad)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        box = arr[y0:y1, x0:x1, :3]
        # background: most common color on the box perimeter
        perim = np.concatenate([box[0], box[-1], box[:, 0], box[:, -1]])
        bg = Counter(map(tuple, perim.tolist())).most_common(1)[0][0]
        bg = np.array(bg, dtype=np.int16)
        diff = np.abs(box.astype(np.int16) - bg).sum(axis=2)
        cand = box[diff > 90]
        if len(cand) == 0:
            continue
        col = Counter(map(tuple, cand.tolist())).most_common(1)[0][0]
        # exclude pixels in box close to the text color
        tdiff = np.abs(arr[y0:y1, x0:x1, :3].astype(np.int16) -
                       np.array(col, dtype=np.int16)).sum(axis=2)
        excl[y0:y1, x0:x1] |= tdiff < 120
        wcol[w_['t']] = '#%02X%02X%02X' % tuple(col)
    # dilate: kill anti-aliased boundary pixels so no outline residue remains
    excl = _dilate(excl, 1)
    return excl, wcol


def trace_image(path, n_colors=12, tol=DP_TOLERANCE_DEFAULT,
                max_dim=MAX_DIM_DEFAULT, ocr=True):
    """Bitmap -> AI document tree (ai_kit LAYERS format).

    Returns (layers, info dict). Layers:
      ['01-颜色01' ...] one per quantized color (named with hex),
      + ['90-可编辑文字(OCR)'] when ocr available and words found.
    """
    import ai_kit as G

    arr, (sx_ratio, sy_ratio) = load_array(path, max_dim)
    th, tw = arr.shape[0], arr.shape[1]

    # OCR first: recognized text pixels get excluded from shape tracing
    # (no ghost outlines under the editable text) and words keep their color.
    # Second pass on inverted image catches light-on-dark text.
    excl = None
    wcol = {}
    words = []
    if ocr:
        words = ocr_words(arr)
        inv = 255 - arr[..., :3]
        for wv in ocr_words(np.dstack([inv, inv, inv]) if arr.shape[2] > 3 else inv):
            if all(abs(wv['x']-u['x']) > 8 or abs(wv['y']-u['y']) > 8
                   for u in words):
                words.append(wv)
        if words:
            excl, wcol = _word_excl_mask(arr, words)
            info_ocr = {'ocr_words': len(words)}
        else:
            info_ocr = {'ocr_words': 0}
    else:
        info_ocr = {'ocr_words': 0}

    colors, idx = quantize(arr, n_colors)

    shapes_all = []
    hexc = lambda c: '#%02X%02X%02X' % c
    for ci, col in enumerate(colors):
        cmask = (idx == ci) if excl is None else ((idx == ci) & ~excl)
        loops, n_loops = trace_mask(cmask, tol)
        for li, lp in enumerate(loops):
            area = abs(_signed_area(lp))
            if area < 4:                       # drop sub-2px specks
                continue
            shapes_all.append({'color': hexc(col), 'ci': ci,
                               'pts': lp, 'area': area,
                               'name': '色块%02d-%02d' % (ci+1, li+1)})
    total_pts = sum(len(s['pts']) for s in shapes_all)
    info = {'trace_size': (tw, th), 'scale': (sx_ratio, sy_ratio),
            'colors': len(colors), 'shapes': len(shapes_all),
            'points': total_pts, 'loops_dropped': 0}

    if total_pts > MAX_TOTAL_POINTS:
        # coarse retry
        tol2 = tol * 2.2
        shapes_all = []
        for ci, col in enumerate(colors):
            loops, _ = trace_mask(idx == ci, tol2)
            for li, lp in enumerate(loops):
                if abs(_signed_area(lp)) < 4:
                    continue
                simp = _simplify(lp, tol2)
                if len(simp) >= 3:
                    shapes_all.append({'color': hexc(col), 'ci': ci,
                                       'pts': simp,
                                       'area': abs(_signed_area(simp)),
                                       'name': '色块%02d-%02d' % (ci+1, li+1)})
        info['points'] = sum(len(s['pts']) for s in shapes_all)
        info['coarse_retry'] = True

    # map trace coords -> page space (fit into PAGE box, preserve aspect)
    PAGE_W, PAGE_H = 2400.0, 1700.0
    fit = min(PAGE_W / tw, PAGE_H / th)
    ox = (PAGE_W - tw*fit) / 2.0
    oy = (PAGE_H - th*fit) / 2.0

    T = G.Transform(PAGE_W, PAGE_H, 1190.55, 841.89)
    def to_ai(pts):
        page = [[p[0]*fit + ox, p[1]*fit + oy] for p in pts]
        return T.pts([[p[0], p[1], p[0], p[1], p[0], p[1]] for p in page])

    # layers grouped by color, in original color order (disjoint regions:
    # any z-order reproduces the image exactly)
    LAYERS = []
    for ci, col in enumerate(colors):
        shs = [s for s in shapes_all if s['ci'] == ci]
        if not shs:
            continue
        shs.sort(key=lambda s: -s['area'])
        group_shapes = []
        for s in shs:
            group_shapes.append({'pts': to_ai(s['pts']), 'closed': True,
                                 'fill': s['color'], 'stroke': s['color'],
                                 'sw': 0.75, 'op': None, 'name': s['name']})
        LAYERS.append({'layer': '位图-%02d-%s' % (ci+1, hexc(col)),
                       'board': 1,
                       'groups': [G.group('色块', shapes=group_shapes)]})
    if not LAYERS:
        LAYERS.append({'layer': '位图-空', 'board': 1,
                       'groups': [G.group('空')]})
        info['warning'] = 'no regions traced - image may be blank'

    # editable OCR text layer on top (pixels already excluded from tracing).
    # words grouped into visual lines: shared baseline + consistent size
    if ocr:
        if words:
            texts = []
            for ln in _group_lines(words):
                size = max(9.0, ln['h'] * fit * 0.78 * T.sy)
                y_ai = -(ln['bottom'] * fit + oy) * T.sy
                for w_ in ln['words']:
                    texts.append(G.text_item(
                        w_['t'],
                        T.tx(w_['x']*fit + ox),
                        y_ai,
                        size, wcol.get(w_['t'], '#000000'), 'start', 'yh'))
            LAYERS.append({'layer': '位图-可编辑文字(OCR)', 'board': 1,
                           'groups': [G.group('识别文字', texts=texts)]})
        info['ocr_words'] = info_ocr['ocr_words']
    info['layers'] = len(LAYERS)
    return LAYERS, info

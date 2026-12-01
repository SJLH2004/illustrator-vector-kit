# -*- coding: utf-8 -*-
"""ai_kit.py - Reusable toolkit: generate native, layered Adobe Illustrator
.ai vector files from Python.

Pipeline:  Python computes geometry  ->  pure-ASCII ExtendScript (JSX)
           ->  pywin32 COM drives Illustrator  ->  doc.saveAs(.ai)

Core idea: everything is described as a plain JSON-able document tree
(layers -> groups -> subgroups -> shapes/texts), and the JSX emitter
recreates each object as a NATIVE Illustrator path/text/group.
Output is fully editable vector art - never bitmap, never merged.

Shape point format (the single contract between Python and JSX):
    [ax, ay, inx, iny, outx, outy]
    anchor (ax,ay); in-handle = handle of the segment ARRIVING at the anchor;
    out-handle = handle of the segment LEAVING it.
Coordinates are Illustrator space (y grows UPWARD) unless noted.
"""

import math, re, json

# ================= SVG path parsing =================

NUM = r'-?\d*\.?\d+'
TOK = re.compile(r'[MmLlHhVvQqCcAaZz]|' + NUM)


def arc_to_beziers(p0, rx, ry, phi, fa, fs, p1):
    """SVG elliptical arc -> list of cubic bezier segments (c1, c2, end)."""
    x1, y1 = p0; x2, y2 = p1
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return []
    phi = math.radians(phi % 360)
    dx2, dy2 = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = math.cos(phi) * dx2 + math.sin(phi) * dy2
    y1p = -math.sin(phi) * dx2 + math.cos(phi) * dy2
    lam = x1p**2 / rx**2 + y1p**2 / ry**2
    if lam > 1:
        s = math.sqrt(lam); rx *= s; ry *= s
    sign = 1 if (fa != fs) else -1
    num = rx**2 * ry**2 - rx**2 * y1p**2 - ry**2 * x1p**2
    den = rx**2 * y1p**2 + ry**2 * x1p**2
    if den == 0: den = 1e-9
    co = sign * math.sqrt(max(0.0, num / den))
    cxp = co * rx * y1p / ry
    cyp = -co * ry * x1p / rx
    cx = math.cos(phi) * cxp - math.sin(phi) * cyp + (x1 + x2) / 2.0
    cy = math.sin(phi) * cxp + math.cos(phi) * cyp + (y1 + y2) / 2.0
    def ang(ux, uy, vx, vy):
        d = math.hypot(ux, uy) * math.hypot(vx, vy)
        if d == 0: d = 1e-9
        c = max(-1.0, min(1.0, (ux * vx + uy * vy) / d))
        a = math.acos(c)
        if ux * vy - uy * vx < 0: a = -a
        return a
    th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry,
              (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dth > 0: dth -= 2 * math.pi
    if fs and dth < 0: dth += 2 * math.pi
    nseg = max(1, int(math.ceil(abs(dth) / (math.pi / 2))))
    delta = dth / nseg
    t = (4.0 / 3.0) * math.tan(delta / 4.0)
    out = []
    th = th1
    for _ in range(nseg):
        cos1, sin1 = math.cos(th), math.sin(th)
        th2 = th + delta
        cos2, sin2 = math.cos(th2), math.sin(th2)
        e1x, e1y = rx * cos1, ry * sin1
        e2x, e2y = rx * cos2, ry * sin2
        edx, edy = -rx * sin1, ry * cos1
        def pt(e):
            X = math.cos(phi) * e[0] - math.sin(phi) * e[1] + cx
            Y = math.sin(phi) * e[0] + math.cos(phi) * e[1] + cy
            return (X, Y)
        c1 = pt((e1x + t * edx, e1y + t * edy))
        ed2x, ed2y = -rx * sin2, ry * cos2
        c2 = pt((e2x - t * ed2x, e2y - t * ed2y))
        out.append((c1, c2, pt((e2x, e2y))))
        th = th2
    return out


def parse_path(d):
    """Parse SVG path data -> list of subpaths.
    Each subpath: {'closed': bool, 'segs': [('L', p) | ('C', c1, c2, p)],
                   'start': (x, y)}"""
    tokens = TOK.findall(d)
    i, n = 0, len(tokens)
    subs, cur = [], None
    start = (0.0, 0.0)
    pos = (0.0, 0.0)
    cmd = None

    def num():
        nonlocal i
        v = float(tokens[i]); i += 1; return v

    def new_sub(pnt):
        nonlocal cur
        cur = {'closed': False, 'segs': [], 'start': pnt}
        subs.append(cur)

    while i < n:
        t = tokens[i]
        if re.match(r'[A-Za-z]', t):
            cmd = t; i += 1
        while True:
            if cmd in 'Zz':
                if cur is not None:
                    cur['closed'] = True
                    pos = cur['start']
                cur = None
                break
            elif cmd in 'Mm':
                p = ((num(), num()) if cmd == 'M'
                     else (pos[0] + num(), pos[1] + num()))
                if cur is not None and (cur['segs'] or cur['closed']):
                    cur = None
                if cur is None:
                    new_sub(p)
                pos = p
                cmd = 'L' if cmd == 'M' else 'l'
            elif cmd in 'Ll':
                p = ((num(), num()) if cmd == 'L'
                     else (pos[0] + num(), pos[1] + num()))
                if cur is None: new_sub(pos)
                cur['segs'].append(('L', p)); pos = p
            elif cmd in 'Hh':
                x = num() if cmd == 'H' else pos[0] + num()
                if cur is None: new_sub(pos)
                cur['segs'].append(('L', (x, pos[1]))); pos = (x, pos[1])
            elif cmd in 'Vv':
                y = num() if cmd == 'V' else pos[1] + num()
                if cur is None: new_sub(pos)
                cur['segs'].append(('L', (pos[0], y))); pos = (pos[0], y)
            elif cmd in 'Qq':
                c = ((num(), num()), (num(), num())) if cmd == 'Q' else \
                    ((pos[0] + num(), pos[1] + num()),
                     (pos[0] + num(), pos[1] + num()))
                p = c[1]
                if cur is None: new_sub(pos)
                c0 = pos
                c1 = (c0[0] + 2.0/3.0*(c[0][0]-c0[0]), c0[1] + 2.0/3.0*(c[0][1]-c0[1]))
                c2 = (p[0] + 2.0/3.0*(c[0][0]-p[0]), p[1] + 2.0/3.0*(c[0][1]-p[1]))
                cur['segs'].append(('C', c1, c2, p)); pos = p
            elif cmd in 'Cc':
                if cmd == 'C':
                    c1 = (num(), num()); c2 = (num(), num()); p = (num(), num())
                else:
                    c1 = (pos[0] + num(), pos[1] + num())
                    c2 = (pos[0] + num(), pos[1] + num())
                    p = (pos[0] + num(), pos[1] + num())
                if cur is None: new_sub(pos)
                cur['segs'].append(('C', c1, c2, p)); pos = p
            elif cmd in 'Aa':
                rx = num(); ry = num(); rotx = num()
                fa = num(); fs = num()
                p = ((num(), num()) if cmd == 'A'
                     else (pos[0] + num(), pos[1] + num()))
                if cur is None: new_sub(pos)
                for c1, c2, pe in arc_to_beziers(pos, rx, ry, rotx, fa, fs, p):
                    cur['segs'].append(('C', c1, c2, pe))
                pos = p
            else:
                break
            if i < n and not re.match(r'[A-Za-z]', tokens[i]):
                continue
            break
    return [s for s in subs if s['segs'] or s['closed']]


def subpath_points(sp):
    """subpath -> list of [ax, ay, inx, iny, outx, outy].

    CORRECT handle mapping (the #1 bug source - do not "simplify"):
      anchor k's in-handle  = c2 of the segment ARRIVING at k  (segs[k-1])
      anchor k's out-handle = c1 of the segment LEAVING k      (segs[k])
    For closed subpaths whose last segment ends back at the start point,
    the duplicate final anchor is dropped and the first anchor's in-handle
    comes from that closing segment's c2."""
    segs = list(sp['segs']); start = sp['start']; closed = sp['closed']
    if not segs:
        return []
    ends = [(s[3] if s[0] == 'C' else s[1]) for s in segs]
    drop_last = closed and abs(ends[-1][0]-start[0]) <= 1e-6 \
                        and abs(ends[-1][1]-start[1]) <= 1e-6
    anchors = [start] + (ends[:-1] if drop_last else ends)
    pts = []
    for k in range(len(anchors)):
        ax, ay = anchors[k]
        if k > 0:
            s = segs[k-1]
            inc = s[2] if s[0] == 'C' else (ax, ay)
        elif closed and drop_last:
            s = segs[-1]
            inc = s[2] if s[0] == 'C' else (ax, ay)
        else:
            inc = (ax, ay)
        if (closed and drop_last) or k < len(segs):
            s = segs[k]
            out = s[1] if s[0] == 'C' else (ax, ay)
        else:
            out = (ax, ay)
        pts.append([ax, ay, inc[0], inc[1], out[0], out[1]])
    return pts


# ================= primitive shape builders =================
# All return lists of [ax, ay, inx, iny, outx, outy] (y-down space is fine;
# transform to AI space at the end).

KAPPA = 0.55228475


def ellipse_pts(cx, cy, rx, ry):
    pts = []
    for idx in range(4):
        t0 = idx * math.pi / 2
        axv = cx + rx * math.cos(t0); ayv = cy + ry * math.sin(t0)
        tx = -rx * math.sin(t0); ty = ry * math.cos(t0)
        pts.append([axv, ayv,
                    axv - tx * KAPPA, ayv - ty * KAPPA,   # in-handle
                    axv + tx * KAPPA, ayv + ty * KAPPA])  # out-handle
    return pts


def rect_pts(x, y, w, h):
    c = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
    return [[c[i][0], c[i][1], c[i][0], c[i][1], c[i][0], c[i][1]]
            for i in range(4)]


def rrect_pts(x, y, w, h, r):
    """Rounded rect. Anchor i: in-handle = H[i][0] (arriving edge/arc end
    handle), out-handle = H[i][1] (leaving arc/edge start handle).
    Swapping these two is what produces the 'bird-beak' knot bug."""
    k = KAPPA * r
    P = [
        (x+r, y),     (x+w-r, y),   (x+w, y+r),   (x+w, y+h-r),
        (x+w-r, y+h), (x+r, y+h),   (x, y+h-r),   (x, y+r)]
    H = [
        [(x+r-k, y),       (x+r+k, y)],        # corner top-left: in=left edge side, out=arc side
        [(x+w-r-k, y),     (x+w-r+k, y)],
        [(x+w, y+r-k),     (x+w, y+r+k)],
        [(x+w, y+h-r-k),   (x+w, y+h-r+k)],
        [(x+w-r+k, y+h),   (x+w-r-k, y+h)],
        [(x+r+k, y+h),     (x+r-k, y+h)],
        [(x, y+h-r+k),     (x, y+h-r-k)],
        [(x, y+r+k),       (x, y+r-k)]]
    pts = []
    for i in range(8):
        ax, ay = P[i]
        (ix, iy), (ox, oy) = H[i][0], H[i][1]
        pts.append([ax, ay, ix, iy, ox, oy])
    return pts


def line_pts(x1, y1, x2, y2):
    return [[x1, y1, x1, y1, x1, y1], [x2, y2, x2, y2, x2, y2]]


def taper_pts(a, b, k, w1, w2):
    """Tapered curved branch (thick at a, thin at b). k = bow amount."""
    dx = b[0]-a[0]; dy = b[1]-a[1]; ln = math.hypot(dx, dy)
    nx = dy/ln; ny = -dx/ln
    mx = (a[0]+b[0])/2 - dy*k; my = (a[1]+b[1])/2 + dx*k
    p0 = (a[0]+nx*w1/2, a[1]+ny*w1/2)
    p1 = (b[0]+nx*w2/2, b[1]+ny*w2/2)
    p2 = (b[0]-nx*w2/2, b[1]-ny*w2/2)
    p3 = (a[0]-nx*w1/2, a[1]-ny*w1/2)
    cA = (mx+nx*w1*0.26, my+ny*w1*0.26)
    cB = (mx-nx*w1*0.26, my-ny*w1*0.26)
    def lerp(p, c, t): return (p[0]+(c[0]-p[0])*t, p[1]+(c[1]-p[1])*t)
    c1a = lerp(p0, cA, 2/3.0); c2a = lerp(p1, cA, 2/3.0)
    c1b = lerp(p2, cB, 2/3.0); c2b = lerp(p3, cB, 2/3.0)
    # closing edge p3->p0 is a straight cut (corner points, no handles)
    return [[p0[0], p0[1], p0[0], p0[1], c1a[0], c1a[1]],
            [p1[0], p1[1], c2a[0], c2a[1], p1[0], p1[1]],
            [p2[0], p2[1], p2[0], p2[1], c1b[0], c1b[1]],
            [p3[0], p3[1], c2b[0], c2b[1], p3[0], p3[1]]]


def tri_pts(tip, b1, b2):
    """Solid triangle (e.g. arrowhead). All points are corners."""
    return [[tip[0], tip[1], tip[0], tip[1], tip[0], tip[1]],
            [b1[0], b1[1], b1[0], b1[1], b1[0], b1[1]],
            [b2[0], b2[1], b2[0], b2[1], b2[0], b2[1]]]


def circle(cx, cy, r, fill=None, stroke=None, sw=0, op=None):
    return {'pts': ellipse_pts(cx, cy, r, r), 'closed': True,
            'fill': fill, 'stroke': stroke, 'sw': sw, 'op': op}


# ================= SVG snippet -> shapes (icon importer) =================

def parse_attrs(s):
    return dict(re.findall(r'([\w-]+)="([^"]*)"', s))


def svg_snippet_to_shapes(snippet, style_map=None):
    """Convert a small SVG fragment (paths/circles/ellipses/rects/texts)
    into (shapes, texts). Supports ${S}/${F}/${W} style placeholders."""
    s = snippet
    for key, val in (style_map or {}).items():
        s = s.replace('${%s}' % key, val)
    shapes, texts = [], []
    for m in re.finditer(r'<(path|circle|ellipse|rect)\s+([^>]*?)/>', s):
        kind, a = m.group(1), parse_attrs(m.group(2))
        fill = a.get('fill'); fill = None if fill in (None, 'none') else fill
        stroke = a.get('stroke'); stroke = None if stroke in (None, 'none') else stroke
        sw = float(a.get('stroke-width', 1))
        op = float(a['opacity']) if 'opacity' in a else None
        if kind == 'path':
            for sp in parse_path(a['d']):
                shapes.append({'pts': subpath_points(sp), 'closed': sp['closed'],
                               'fill': fill, 'stroke': stroke, 'sw': sw, 'op': op})
        elif kind == 'circle':
            shapes.append(dict(circle(float(a['cx']), float(a['cy']), float(a['r']),
                                      fill, stroke, sw, op)))
        elif kind == 'ellipse':
            shapes.append(dict(circle(float(a['cx']), float(a['cy']),
                                      fill=fill, stroke=stroke, sw=sw, op=op),
                               closed=True))
            shapes[-1]['pts'] = ellipse_pts(float(a['cx']), float(a['cy']),
                                            float(a['rx']), float(a['ry']))
        elif kind == 'rect':
            shapes.append({'pts': rect_pts(float(a['x']), float(a['y']),
                                           float(a['width']), float(a['height'])),
                           'closed': True, 'fill': fill, 'stroke': stroke,
                           'sw': sw, 'op': op})
    for m in re.finditer(r'<text\s+([^>]*?)>([^<]+)</text>', s):
        a = parse_attrs(m.group(1))
        texts.append({'t': m.group(2), 'x': float(a['x']), 'y': float(a['y']),
                      'size': float(a.get('font-size', 16)),
                      'color': a.get('fill', '#000000'),
                      'align': a.get('text-anchor', 'start').replace('middle', 'middle') or 'start',
                      'font': 'kt'})
    return shapes, texts


# ================= coordinate transform helpers =================

class Transform(object):
    """Page space (y down, arbitrary units) -> AI space (y up, points)."""

    def __init__(self, page_w, page_h, art_w, art_h, board=0, board_offset=0.0):
        self.sx = art_w / page_w
        self.sy = art_h / page_h
        self.board = board
        self.xoff = board_offset * board  # px offset per extra artboard

    def tx(self, x):
        return x * self.sx + self.xoff

    def ty(self, y):
        return -y * self.sy

    def pts(self, pts):
        return [[self.tx(p[0]), self.ty(p[1]),
                 self.tx(p[2]), self.ty(p[3]),
                 self.tx(p[4]), self.ty(p[5])] for p in pts]

    def shape(self, s, off=(0.0, 0.0)):
        out = dict(s)
        out['pts'] = self.pts([[p[0]+off[0], p[1]+off[1],
                                p[2]+off[0], p[3]+off[1],
                                p[4]+off[0], p[5]+off[1]] for p in s['pts']])
        if s.get('sw'):
            out['sw'] = s['sw'] * min(self.sx, self.sy)
        return out

    def text(self, t, off=(0.0, 0.0)):
        """t: {'t','x','y'(baseline,page space),'size','color','align','font'}"""
        size = t['size'] * self.sy
        baseline = (t['y'] + off[1]) * self.sy
        return {'t': t['t'], 'x': self.tx(t['x'] + off[0]), 'y': 0.85*size - baseline,
                'size': size, 'color': t.get('color', '#000000'),
                'align': t.get('align', 'start'), 'font': t.get('font', 'yh')}


# ================= document model =================
# LAYERS = [{'layer': name, 'board': 1-based artboard index or 0 (span all),
#            'groups': [ {'name', 'shapes': [...], 'texts': [...],
#                         'subgroups': [...] } ] }]

def group(name, shapes=None, texts=None, subgroups=None):
    return {'name': name, 'shapes': shapes or [], 'texts': texts or [],
            'subgroups': subgroups or []}


def text_item(t, x, y, size, color, align='start', font='yh', name=None):
    d = {'t': t, 'x': x, 'y': y, 'size': size, 'color': color,
         'align': align, 'font': font}
    if name: d['name'] = name
    return d


# ================= JSX emitter =================

JSX_TEMPLATE = r'''#target illustrator
(function(){
var DATA = @@DATA@@;
var OUT_AI = "@@OUT_AI@@";
var ART_W = @@ART_W@@, ART_H = @@ART_H@@;
var PAGE_W = @@PAGE_W@@, PAGE_H = @@PAGE_H@@;
var BOARDS = @@BOARDS@@;
var FONTS = @@FONTS@@;
var CLOSE_PREFIX = @@CLOSE_PREFIX@@;

function makeColor(h){
  var c = new RGBColor();
  c.red = parseInt(h.substr(1,2),16);
  c.green = parseInt(h.substr(3,2),16);
  c.blue = parseInt(h.substr(5,2),16);
  return c;
}

// close stale docs from previous runs (never touches user-opened files
// whose names do not start with the prefixes above)
for (var di = app.documents.length - 1; di >= 0; di--) {
  var dn = app.documents[di].name;
  for (var pi = 0; pi < CLOSE_PREFIX.length; pi++) {
    if (dn.indexOf(CLOSE_PREFIX[pi]) === 0) {
      app.documents[di].close(SaveOptions.DONOTSAVECHANGES);
      break;
    }
  }
}

var preset = new DocumentPreset();
preset.width = PAGE_W;
preset.height = 900;
preset.colorMode = DocumentColorSpace.RGB;
var doc;
try{ doc = app.documents.addDocument("Print", preset); }
catch(e){ doc = app.documents.add(DocumentColorSpace.RGB, PAGE_W, 900); }
while(doc.artboards.length > 1){ doc.artboards[doc.artboards.length-1].remove(); }
doc.artboards[0].artboardRect = [0, 0, ART_W, -ART_H];
for(var bi=1; bi<BOARDS; bi++){
  doc.artboards.add([bi*ART_W, 0, (bi+1)*ART_W, -ART_H]);
}

function addShape(grp, s, idx){
  var p = grp.pathItems.add();
  var arr = [];
  for(var i=0;i<s.pts.length;i++){ arr.push([s.pts[i][0], s.pts[i][1]]); }
  p.setEntirePath(arr);
  p.closed = !!s.closed;
  for(var i=0;i<s.pts.length;i++){
    var pp = p.pathPoints[i];
    pp.leftDirection = [s.pts[i][2], s.pts[i][3]];
    pp.rightDirection = [s.pts[i][4], s.pts[i][5]];
    // ALWAYS CORNER: keeps bezier handles exactly as computed.
    // SMOOTH makes Illustrator recompute (symmetrize) handles -> distortion.
    pp.pointType = PointType.CORNER;
  }
  if(s.fill){ p.filled = true; p.fillColor = makeColor(s.fill); } else { p.filled = false; }
  if(s.stroke){
    p.stroked = true;
    p.strokeColor = makeColor(s.stroke);
    p.strokeWidth = s.sw || 1;
    try{ p.strokeCap = StrokeCap.ROUNDENDCAP; }catch(e){}
    try{ p.strokeJoin = StrokeJoin.ROUNDJOIN; }catch(e2){ try{ p.strokeJoin = 1; }catch(e3){} }
  } else { p.stroked = false; }
  if(s.op !== undefined && s.op !== null && s.op < 1){ p.opacity = Math.round(s.op*100); }
  p.name = s.name || ("shape-" + idx);
  return p;
}

function pickFont(list){
  for(var i=0;i<list.length;i++){
    try{ return app.textFonts.getByName(list[i]); }catch(e){}
  }
  return null;
}
var fontCache = {};
function fontFor(key){
  if(fontCache[key]) return fontCache[key];
  var f = pickFont(FONTS[key] || ["ArialMT"]);
  fontCache[key] = f;
  return f;
}

function addText(grp, s, idx){
  var t = grp.textFrames.add();
  t.contents = s.t;
  t.textRange.characterAttributes.size = s.size;
  t.textRange.characterAttributes.fillColor = makeColor(s.color);
  try{
    var f = fontFor(s.font || "yh");
    if(f){ t.textRange.characterAttributes.textFont = f; }
  }catch(e){}
  var x = s.x;
  if(s.align === "middle"){ x = s.x - t.width/2; }
  else if(s.align === "end"){ x = s.x - t.width; }
  t.position = [x, s.y];
  t.name = s.name || s.t;
  return t;
}

function newGroup(parent, name){
  var g = parent.groupItems.add();
  g.name = name;
  return g;
}

function fillGroup(grp, G){
  var k;
  if(G.shapes){ for(k=0;k<G.shapes.length;k++){ addShape(grp, G.shapes[k], k); } }
  if(G.texts){ for(k=0;k<G.texts.length;k++){ addText(grp, G.texts[k], k); } }
  if(G.subgroups){
    for(var si=0; si<G.subgroups.length; si++){
      var SG = G.subgroups[si];
      var sgrp = newGroup(grp, SG.name);
      fillGroup(sgrp, SG);
    }
  }
}

for(var li=0; li<DATA.length; li++){
  var L = DATA[li];
  var lay = doc.layers.add();
  lay.name = L.layer;
  for(var gi=0; gi<L.groups.length; gi++){
    var grp = newGroup(lay, L.groups[gi].name);
    fillGroup(grp, L.groups[gi]);
  }
}

// drop the empty default layer
for (var li2 = doc.layers.length - 1; li2 >= 0; li2--) {
  var L2 = doc.layers[li2];
  if (L2.groupItems.length === 0 && L2.pathItems.length === 0 &&
      L2.textFrames.length === 0) { L2.remove(); }
}

var f = new File(OUT_AI);
var so = new IllustratorSaveOptions();
try{ so.compatibility = Compatibility.ILLUSTRATOR17; }catch(e){}
doc.saveAs(f, so);
"saved";
})()
'''


def ascii_escape(s):
    """Escape non-ASCII chars as \\uXXXX for embedding in ExtendScript."""
    return ''.join(c if ord(c) < 128 else '\\u%04x' % ord(c) for c in s)


def emit_jsx(layers, out_ai_path, art_w, art_h, page_w=2400, page_h=1700,
             boards=1, fonts=None, close_prefixes=("Untitled",),
             jsx_path=None):
    """Emit pure-ASCII ExtendScript and return its path.

    fonts: {'yh': [...names], 'kt': [...]} - font candidate lists, tried in
    order via app.textFonts.getByName. Defaults suit Chinese Windows."""
    if fonts is None:
        fonts = {'yh': ['MicrosoftYaHei', 'Microsoft YaHei', 'SimHei'],
                 'kt': ['STKaiti', 'KaiTi', 'SimSun']}
    data = [{'layer': L['layer'], 'board': L.get('board', 1),
             'groups': L['groups']} for L in layers]
    jsx = (JSX_TEMPLATE
           .replace('@@DATA@@', json.dumps(data, ensure_ascii=True, separators=(',', ':')))
           .replace('@@OUT_AI@@', ascii_escape(out_ai_path.replace('\\', '/')))
           .replace('@@ART_W@@', repr(art_w))
           .replace('@@ART_H@@', repr(art_h))
           .replace('@@PAGE_W@@', repr(page_w))
           .replace('@@PAGE_H@@', repr(page_h))
           .replace('@@BOARDS@@', repr(boards))
           .replace('@@FONTS@@', json.dumps(fonts, ensure_ascii=True))
           .replace('@@CLOSE_PREFIX@@',
                    json.dumps(list(close_prefixes), ensure_ascii=True)))
    assert all(ord(c) < 128 for c in jsx), \
        'non-ASCII leaked into JSX - encode Chinese as \\uXXXX escapes'
    if jsx_path is None:
        jsx_path = out_ai_path.rsplit('/', 1)[-1].rsplit('.', 1)[0] + '.jsx'
    with open(jsx_path, 'w') as fh:
        fh.write(jsx)
    return jsx_path


def doc_stats(layers):
    """Total shapes/texts/groups, for a sanity print before running."""
    n_s = n_t = n_g = 0
    def walk(g):
        nonlocal n_s, n_t, n_g
        n_g += 1
        n_s += len(g.get('shapes') or [])
        n_t += len(g.get('texts') or [])
        for sg in g.get('subgroups') or []:
            walk(sg)
    for L in layers:
        for g in L['groups']:
            walk(g)
    return {'layers': len(layers), 'groups': n_g, 'shapes': n_s, 'texts': n_t}

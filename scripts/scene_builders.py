# -*- coding: utf-8 -*-
"""scene_builders.py - Engine B helpers: natural-language description ->
structured scene -> native .ai. The AGENT converts NL into a scene spec
(box/edge lists etc.) at runtime; these builders turn specs into ai_kit
LAYERS deterministically.

Scenario -> builder mapping:
  流程图/架构图  -> flowchart_layers()      (this file)
  树状图/思维导图 -> example_mindmap.py pattern (taper branches + nodes)
  图标           -> ai_kit.svg_snippet_to_shapes (hand-written SVG snippets)
  图表           -> ai_kit primitives (rects for bars, ellipse arcs for pie)
  地图           -> GeoJSON->paths pattern (load GeoJSON, project, then ai_kit primitives)

Flowchart layout: serpentine (boustrophedon) grid - row-major with
alternating direction, which keeps connector crossings minimal without a
full edge-routing engine. Connectors attach to box edges (never centers),
orthogonal elbows only.
"""
import math
import ai_kit as G


def flowchart_layers(title, steps, colors=None, canvas=(2400.0, 1700.0),
                     cols=4, box=(420.0, 130.0), gap_x=110.0, gap_y=170.0,
                     start=(120.0, 380.0), fill='#EAF2FA',
                     line='#2E5E8C', text_color='#22344F'):
    """steps: list of str (or {'text','color','fill'} dicts).
    Returns LAYERS ready for ai_kit.emit_jsx."""
    colors = colors or ['#2E5E8C', '#2E7D5B', '#C0392B', '#7D3C98', '#D35400']
    items = [s if isinstance(s, dict) else {'text': s} for s in steps]
    n = len(items)
    rows = math.ceil(n / float(cols))

    # serpentine grid positions
    centers = []
    for i, it in enumerate(items):
        r, c0 = divmod(i, cols)
        c = c0 if r % 2 == 0 else (cols - 1 - c0)
        x = start[0] + c * (box[0] + gap_x) + box[0] / 2
        y = start[1] + r * (box[1] + gap_y) + box[1] / 2
        centers.append({'i': i, 'c': (x, y), 'r': r, 'col': c, 'it': it})

    groups = []

    # title band
    groups.append(G.group('标题', texts=[
        G.text_item(title, start[0], start[1] - 220, 64, line, 'start', 'yh')]))

    # boxes (each its own subgroup: 边框+文字 separately editable)
    box_shapes = []
    box_texts = []
    for cd in centers:
        x, y = cd['c']
        it = cd['it']
        f = it.get('fill', fill)
        s = it.get('color', line)
        box_shapes.append({'pts': G.rrect_pts(x - box[0]/2, y - box[1]/2,
                                              box[0], box[1], 18),
                           'closed': True, 'fill': f, 'stroke': s,
                           'sw': 3, 'op': None,
                           'name': '步骤%02d' % (cd['i'] + 1)})
        # font size shrinks for long text
        t = it['text']
        size = 40 if len(t) <= 10 else (34 if len(t) <= 16 else 28)
        box_texts.append(G.text_item(
            t, x, y + size * 0.36, size, text_color, 'middle', 'yh',
            name='步骤%02d文字' % (cd['i'] + 1)))
    groups.append(G.group('流程节点', shapes=box_shapes, texts=box_texts))

    # connectors between consecutive steps
    conn = []
    L, R = box[0] / 2, box[1] / 2
    for k in range(n - 1):
        a = centers[k]['c']; b = centers[k+1]['c']
        ar = centers[k]['r']; br = centers[k+1]['r']
        pts = []
        if ar == br:
            if b[0] > a[0]:                       # rightwards
                pts = [(a[0]+L, a[1]), (b[0]-L, a[1])]
                tip_dir = (1, 0)
            else:                                 # leftwards (serpentine turn)
                pts = [(a[0]-L, a[1]), (b[0]+L, a[1])]
                tip_dir = (-1, 0)
        elif br == ar + 1:                        # next row
            if b[0] > a[0] + 1:                   # turn-down in same col area
                pts = [(a[0]+L, a[1]), (a[0]+L+gap_x/2, a[1]),
                       (a[0]+L+gap_x/2, b[1]), (b[0]-L, b[1])]
                tip_dir = (1, 0)
            else:                                 # drop straight down
                pts = [(a[0], a[1]+R), (a[0], b[1]-R)]
                tip_dir = (0, 1)
        else:
            # multi-row jump: down, across, down
            midy = (a[1] + R + b[1] - R) / 2
            pts = [(a[0], a[1]+R), (a[0], midy), (b[0], midy), (b[0], b[1]-R)]
            tip_dir = (0, 1)
        col = centers[k+1]['it'].get('color', line)
        # orthogonal polyline with round caps
        d = {'pts': [], 'closed': False, 'fill': None, 'stroke': col,
             'sw': 5, 'op': None, 'name': '连线%02d' % (k+1)}
        # polyline as a single path with corner anchors
        d['pts'] = [[p[0], p[1], p[0], p[1], p[0], p[1]] for p in pts]
        conn.append(d)
        # arrowhead at final segment tip
        tip = pts[-1]
        dx, dy = tip_dir
        size = 22
        if dx:  # horizontal
            b1 = (tip[0] - dx*size, tip[1] - size*0.85)
            b2 = (tip[0] - dx*size, tip[1] + size*0.85)
        else:   # vertical
            b1 = (tip[0] - size*0.85, tip[1] - dy*size)
            b2 = (tip[0] + size*0.85, tip[1] - dy*size)
        conn.append({'pts': G.tri_pts(tip, b1, b2), 'closed': True,
                     'fill': col, 'stroke': None, 'sw': 0, 'op': None,
                     'name': '箭头%02d' % (k+1)})
    groups.append(G.group('连接线与箭头', shapes=conn))

    # background
    bg = {'pts': G.rect_pts(0, 0, canvas[0], canvas[1]), 'closed': True,
          'fill': '#FFFFFF', 'stroke': None, 'sw': 0, 'op': None}
    groups.insert(0, G.group('页面底色', shapes=[bg]))

    # page space (y down) -> AI space (y up)
    T = G.Transform(canvas[0], canvas[1], 1190.55, 841.89)
    def xf_group(grp):
        out = dict(grp)
        out['shapes'] = [dict(s, pts=T.pts(s['pts']),
                              **({'sw': s['sw'] * min(T.sx, T.sy)} if s.get('sw') else {}))
                         for s in grp.get('shapes') or []]
        out['texts'] = [T.text(t) for t in grp.get('texts') or []]
        for sg in grp.get('subgroups') or []:
            xf_group(sg)
        return out
    groups = [xf_group(gr) for gr in groups]

    return [{'layer': '01-流程图', 'board': 1, 'groups': groups}]

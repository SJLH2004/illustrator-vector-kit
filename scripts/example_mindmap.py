# -*- coding: utf-8 -*-
"""Minimal end-to-end example: build a tiny 3-branch mind map as a native
layered .ai file. Run:
    python example_mindmap.py            # emits example_map.jsx
    python run_ai_com.py example_map.jsx # drives Illustrator, saves .ai
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ai_kit as G

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_AI = os.path.join(OUT_DIR, 'example_map.ai').replace('\\', '/')

PAGE_W, PAGE_H = 2400.0, 1700.0
ART_W, ART_H = 1190.55, 841.89
CX, CY = 1200.0, 850.0
T = G.Transform(PAGE_W, PAGE_H, ART_W, ART_H)

COLORS = ['#C0392B', '#2E7D5B', '#2E5E8C']
BRANCHES = [
    {'name': '分支甲', 'angle': -90, 'k': 0.10},
    {'name': '分支乙', 'angle': 30,  'k': -0.10},
    {'name': '分支丙', 'angle': 150, 'k': 0.10},
]

groups = []

# paper background
bg = {'pts': T.pts(G.rect_pts(0, 0, PAGE_W, PAGE_H)), 'closed': True,
      'fill': '#FBF7EA', 'stroke': None, 'sw': 0, 'op': None}
groups.append(G.group('纸张底色', shapes=[bg]))

# center node
center = {'pts': T.pts(G.ellipse_pts(CX, CY, 170, 150)),
          'closed': True, 'fill': '#FBE9C8', 'stroke': '#C0392B', 'sw': 5, 'op': None}
groups.append(G.group('中心节点', shapes=[center], texts=[
    G.text_item('示例中心', T.tx(CX),
                0.85 * 44 * T.sy - CY * T.sy - 60 * T.sy,
                44 * T.sy, '#8a2f1d', 'middle', 'kt')]))

# branches
for i, br in enumerate(BRANCHES):
    c = COLORS[i]
    a = math.radians(br['angle'])
    d = (math.cos(a), math.sin(a))
    p1 = (CX + d[0] * 480, CY + d[1] * 480)          # category node center
    main = {'pts': T.pts(G.taper_pts((CX + d[0]*180, CY + d[1]*180),
                                     (CX + d[0]*345, CY + d[1]*345),
                                     br['k'], 26, 12)),
            'closed': True, 'fill': c, 'stroke': None, 'sw': 0, 'op': None}
    node = {'pts': T.pts(G.ellipse_pts(p1[0], p1[1], 130, 62)),
            'closed': True, 'fill': '#FDEDEC', 'stroke': c, 'sw': 4, 'op': None}
    sub = G.group('分支%d-%s' % (i+1, br['name']), subgroups=[
        G.group('主枝条', shapes=[main]),
        G.group('分类节点', shapes=[node], texts=[
            G.text_item(br['name'], T.tx(p1[0]),
                        0.85 * 38 * T.sy - (p1[1] + 14) * T.sy,
                        38 * T.sy, c, 'middle', 'kt')]),
    ])
    groups.append(sub)

layers = [{'layer': '01-示例思维导图', 'board': 1, 'groups': groups}]

print('doc stats:', G.doc_stats(layers))
jsx = G.emit_jsx(layers, OUT_AI, ART_W, ART_H, PAGE_W, PAGE_H, boards=1,
                 close_prefixes=('example_map', 'Untitled', '未标题'),
                 jsx_path=os.path.join(OUT_DIR, 'example_map.jsx'))
print('jsx emitted:', jsx)
print('next: python run_ai_com.py example_map.jsx')

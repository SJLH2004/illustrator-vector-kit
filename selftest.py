#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Self-test —— 不需要 Illustrator 的那部分能力全部真跑一遍。

覆盖：
  1. 所有脚本编译
  2. 几何基元 / SVG 片段导入
  3. JSX 发射：纯 ASCII、占位符全部替换、产物可读
  4. 引擎 B：流程图 spec → LAYERS → JSX
  5. 引擎 A：合成扁平位图 → 量化/追踪 → LAYERS → JSX
  6. OCR（可选）：装了 pytesseract + tesseract 才跑，否则跳过

需要 Illustrator 才能做的（COM 发射、文档树枚举）不在自动测试范围内。

用法:
    python selftest.py
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

# Windows 控制台/管道默认 cp1252，直接 print 中文会抛 UnicodeEncodeError。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

failures = []


def check(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - 报告后继续，不中断整套
        failures.append(name)
        print("  FAIL  %s" % name)
        print("        %s" % exc)
    else:
        print("  PASS  %s" % name)


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def read_ascii_jsx(path):
    with open(path, "rb") as fh:
        data = fh.read()
    require(all(b < 128 for b in data), "JSX 不是纯 ASCII")
    return data.decode("ascii")


def main():
    print("illustrator-vector-kit self-test")
    print()
    tmp = tempfile.mkdtemp(prefix="aivec-")
    try:
        _suite(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if failures:
        print("FAILED %d check(s): %s" % (len(failures), ", ".join(failures)))
        return 1
    print("all checks passed")
    return 0


def _suite(tmp):
    def t_compile():
        files = sorted(f for f in os.listdir(SCRIPTS) if f.endswith(".py"))
        require(files, "scripts/ 下没有脚本")
        for f in files:
            with open(os.path.join(SCRIPTS, f), encoding="utf-8") as fh:
                compile(fh.read(), f, "exec")
        print("        %d 个脚本编译通过" % len(files))

    def t_geometry():
        import ai_kit as G
        shapes = [
            G.circle(300, 300, 100, fill="#2E5E8C"),
            {"pts": G.rrect_pts(50, 50, 200, 120, 18), "closed": True,
             "fill": "#C0392B", "stroke": None, "sw": 0, "op": None},
        ]
        require(len(shapes) == 2, "基元构造失败")
        require(len(G.rrect_pts(0, 0, 100, 60, 10)) >= 8, "圆角矩形点数过少")
        ell = G.ellipse_pts(0, 0, 50, 30)
        require(len(ell) >= 4, "椭圆锚点数过少: %d" % len(ell))
        require(all(len(p) == 6 for p in ell), "椭圆锚点格式应为 [x,y,inX,inY,outX,outY]")
        svg = ('<path d="M 0 0 L 100 0 L 100 100 Z" fill="#123456"/>'
               '<circle cx="50" cy="50" r="20" fill="#abcdef"/>')
        sh_svg, _tx = G.svg_snippet_to_shapes(svg)
        require(len(sh_svg) >= 2, "SVG 片段导入形状数不足: %d" % len(sh_svg))

    def t_emit():
        import ai_kit as G
        layers = [{"layer": "01-测试", "board": 1, "groups": [
            G.group("背景", shapes=[{
                "pts": G.rect_pts(0, 0, 1000, 700), "closed": True,
                "fill": "#FFFFFF", "stroke": None, "sw": 0, "op": None}]),
            G.group("图形", shapes=[G.circle(300, 300, 120, fill="#2E5E8C")],
                    texts=[G.text_item("测试文字", 300, 500, 40, "#22344F",
                                       "middle", "yh")]),
        ]}]

        stats = G.doc_stats(layers)
        require(stats["groups"] == 2, "groups 统计不对: %r" % stats)
        require(stats["shapes"] == 2, "shapes 统计不对: %r" % stats)
        require(stats["texts"] == 1, "texts 统计不对: %r" % stats)

        jsx_path = G.emit_jsx(
            layers,
            os.path.join(tmp, "emit_test.ai").replace("\\", "/"),
            1190.55, 841.89,
            jsx_path=os.path.join(tmp, "emit_test.jsx"))
        require(os.path.isfile(jsx_path), "jsx 没有写出来")
        text = read_ascii_jsx(jsx_path)
        require("@@" not in text, "JSX 里还有未替换的占位符")
        require("emit_test.ai" in text.replace("\\", "/"), "输出路径没注入")
        require(len(text) > 2000, "JSX 长度异常: %d" % len(text))

    def t_engine_b():
        import ai_kit as G
        import scene_builders as SB
        layers = SB.flowchart_layers(
            "订单处理流程",
            ["提交订单", "校验库存", "在线支付", "仓库发货", "确认收货", "流程完成"],
            cols=3)
        stats = G.doc_stats(layers)
        require(stats["shapes"] >= 8, "流程图形状过少: %r" % stats)
        require(stats["texts"] >= 6, "流程图文字过少: %r" % stats)
        jsx_path = G.emit_jsx(
            layers, os.path.join(tmp, "flow.ai").replace("\\", "/"),
            1190.55, 841.89, jsx_path=os.path.join(tmp, "flow.jsx"))
        read_ascii_jsx(jsx_path)

    def t_engine_a():
        from PIL import Image, ImageDraw
        import ai_kit as G
        import raster_trace as RT
        src = os.path.join(tmp, "flat.png")
        img = Image.new("RGB", (600, 450), "#FFFFFF")
        d = ImageDraw.Draw(img)
        d.rectangle((60, 60, 300, 240), fill="#2E5E8C")
        d.ellipse((330, 60, 560, 290), fill="#C0392B")
        d.polygon([(80, 300), (300, 300), (190, 420)], fill="#2E7D5B")
        img.save(src)

        layers, info = RT.trace_image(src, n_colors=6, ocr=False)
        require(info["colors"] >= 3, "量化颜色过少: %r" % info)
        require(info["layers"] >= 2, "追踪图层过少: %r" % info)
        stats = G.doc_stats(layers)
        require(stats["shapes"] >= 3, "追踪形状过少: %r" % stats)

        jsx_path = G.emit_jsx(
            layers, os.path.join(tmp, "traced.ai").replace("\\", "/"),
            1190.55, 841.89, jsx_path=os.path.join(tmp, "traced.jsx"))
        read_ascii_jsx(jsx_path)

    def t_ocr_optional():
        try:
            import pytesseract  # noqa: F401
            import raster_trace as RT
        except Exception:
            print("  SKIP  OCR（未安装 pytesseract）")
            return
        if not RT._resolve_tesseract():
            print("  SKIP  OCR（找不到 tesseract 可执行文件）")
            return

        from PIL import Image, ImageDraw, ImageFont
        font = None
        for cand in (r"C:\Windows\Fonts\arial.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                     "/System/Library/Fonts/Helvetica.ttc"):
            if os.path.isfile(cand):
                try:
                    font = ImageFont.truetype(cand, 56)
                    break
                except Exception:
                    font = None
        if font is None:
            print("  SKIP  OCR（找不到可用字体）")
            return

        src = os.path.join(tmp, "ocr.png")
        img = Image.new("RGB", (700, 220), "#FFFFFF")
        ImageDraw.Draw(img).text((30, 60), "Hello OCR 123", font=font, fill="#000000")
        img.save(src)

        _layers, info = RT.trace_image(src, n_colors=4, ocr=True)
        require(info.get("ocr_words", 0) >= 1, "OCR 没识别出文字: %r" % info)
        print("        OCR 识别到 %d 个词盒" % info["ocr_words"])

    check("脚本编译", t_compile)
    check("几何基元与 SVG 导入", t_geometry)
    check("JSX 发射（纯 ASCII / 占位符）", t_emit)
    check("引擎 B：流程图 → JSX", t_engine_b)
    check("引擎 A：位图 → 追踪 → JSX", t_engine_a)
    check("OCR（可选）", t_ocr_optional)


if __name__ == "__main__":
    sys.exit(main())

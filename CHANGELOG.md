# Changelog

## v1.0.0 — 2026-12-01

首次公开。

- `scripts/ai_kit.py` —— 几何基元（`rect` / `rrect` / `ellipse` / `taper` / `tri` /
  `circle` / `line` / SVG 片段导入）、页面坐标 → AI 坐标的 `Transform`、
  以及把 `LAYERS` 发射成**纯 ASCII ExtendScript** 的 `emit_jsx()`。
- `scripts/raster_trace.py` —— 位图量化、有向边界追踪成环、轮廓简化；
  可选 OCR（正色 + 反色两遍识别、按视觉行分组、文字原色回填、命中像素从追踪中剔除）。
- `scripts/scene_builders.py` —— 流程图 / 架构图的蛇形布局构建器。
- `scripts/example_mindmap.py` —— 最小端到端示例（树状图）。
- `scripts/run_ai_com.py` —— pywin32 COM 通道驱动 Illustrator 执行 jsx。
- `references/pitfalls.md` —— 15 条实测铁律：贝塞尔手柄映射、`CORNER`、纯 ASCII、
  文档占用、多余画板、空图层、重复绘制、COM 枚举不可靠、SVG 转换、字体降级、
  位图追踪约定、OCR 重影等。
- `selftest.py` —— 不需要 Illustrator：脚本编译、几何基元、JSX 发射断言
  （纯 ASCII / 占位符全部替换）、流程图、位图追迹；OCR 用例在缺少依赖时自动跳过。

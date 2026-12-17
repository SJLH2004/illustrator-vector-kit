# illustrator-vector-kit

[![CI](https://github.com/SJLH2004/illustrator-vector-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/SJLH2004/illustrator-vector-kit/actions/workflows/ci.yml)
![CI coverage](https://img.shields.io/badge/CI-Linux%20%2B%20Windows-informational)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Illustrator](https://img.shields.io/badge/Illustrator-2023-FF9A00)

**把位图或一句自然语言描述，变成 Illustrator 原生可编辑的 `.ai` 工程文件。**

*Turn a bitmap or a natural-language description into a natively editable Adobe
Illustrator `.ai` file — real layers, real paths, real text frames, never merged.*

---

### English overview

Most "bitmap → vector" tools hand you an SVG or one merged blob. This toolkit drives
Adobe Illustrator directly through ExtendScript, so the output is real document
structure you can keep editing:

- **Engine A — bitmap → vectors.** Quantise to ≤64 colours, trace closed boundaries,
  simplify; one *named layer per colour*. Optional OCR turns text into **editable
  text frames** (two-pass recognition for light-on-dark text, visual-line grouping,
  ghost outlines removed).
- **Engine B — description → layout.** A scene spec becomes `LAYERS`, emitted as
  pure-ASCII ExtendScript and executed over COM. Ships a flowchart builder
  (serpentine layout), a mind-map example and an SVG-fragment importer.

The real value is [`references/pitfalls.md`](references/pitfalls.md): 15 hard-won
rules — bezier handle mapping (get it backwards and every curve spirals),
`PointType.CORNER` everywhere, ASCII-only JSX, foreground-document conflicts, stray
artboards, the empty default layer, pywin32 enumeration being unreliable, OCR
ghosting, and more.

```bash
pip install numpy pillow           # core
python scripts/example_mindmap.py  # engine B: emits JSX (no Illustrator needed)
python selftest.py                 # geometry, JSX emit, tracing — no Illustrator
```

The COM step (creating the actual `.ai`) needs Illustrator 2023 on Windows; everything
else runs anywhere.

---

## 它解决什么问题

大多数「图片转矢量」工具给你一个 SVG 或者一张合并过的图形，在 Illustrator 里
本质还是「一整块」。而这个工具包用 ExtendScript 直接建文档，产出的是：

- 每个量化颜色一个**命名图层**（`位图-01-#2E5E8C`），色块逐个命名
- 引擎 B 按语义分层：`01-流程图` 下面分 标题 / 流程节点 / 连接线与箭头 / 页面底色
- 文字优先 OCR 成**可编辑 textFrame**（含中文），无 OCR 环境时降级为矢量轮廓

## 两条引擎

| 引擎 | 输入 | 入口 |
|---|---|---|
| **A · 位图转矢量** | PNG / JPG / BMP / WEBP / GIF（多帧取首帧） | `scripts/raster_trace.py` → `trace_image()` |
| **B · 自然语言生成** | 场景规格（节点表 / 连线 / 配色 / 画布比例） | `scripts/scene_builders.py` + `scripts/ai_kit.py` |

引擎 B 的流程是：Agent 把用户描述解析成场景规格 → 构建器生成 `LAYERS` →
`ai_kit.emit_jsx()` 发射纯 ASCII 的 ExtendScript → `run_ai_com.py` 通过 COM 驱动
Illustrator 执行并保存 `.ai`。

### 能力边界（接活前先看）

| 能做 ✅ | 勉强可做 ⚠️ | 做不到 ❌ |
|---|---|---|
| 平面色块图形（图标 / logo / 几何构成 / 扁平插画，≤16 色最佳） | 渐变、阴影、纹理 → 量化成色阶近似（海报化） | 照片级还原（转出的是海报化艺术，不是照片矢量） |
| 线条图、示意图、截图中的扁平图表 | 文字 → 优先 OCR 成可编辑文本；无 OCR 时成为矢量轮廓 | 从位图恢复原始图层名 / 智能对象 / 蒙版 |
| 树状图、流程图、信息图、图表、地图（生成式） | 复杂嵌套花纹（细节 <2px 会丢） | 全自动连接线布线（流程图用蛇形布局近似） |
| 文字输入 → 确定性生成矢量版面 | 手绘笔触感 → 抖动滤镜 / 锥形路径模拟 | 生成位图里不存在的"照片写实"内容 |

**判定口诀**：颜色少、形状平、文字少 → 好；色多、渐变、纹理 → 降级预警；
照片 → 明确告知是海报化。

## 安装

```bash
pip install -r requirements.txt      # numpy + Pillow（核心）
pip install pypdfium2                # 可选：渲染 .ai 预览（PDF 兼容格式）
pip install pytesseract              # 可选：OCR 文字识别
pip install pywin32                  # Windows：驱动 Illustrator 的唯一通道
```

- Illustrator **2023**（27.3.1 实测）；更早版本未验证。
- COM 通道**只认 pywin32**：PowerShell `New-Object -ComObject` 与 `cscript`
  在受限宿主里会被安全策略拦截。
- OCR 需要 Tesseract 5.x + `chi_sim` / `eng` 语言包；可执行文件路径用
  `TESSERACT_CMD` 环境变量指定。

## 快速开始

**引擎 B：思维导图示例（不用 Illustrator 也能先看产物）**

```bash
python scripts/example_mindmap.py              # 生成 scripts/example_map.jsx
python scripts/run_ai_com.py scripts/example_map.jsx   # 驱动 AI，保存 example_map.ai
```

**引擎 A：位图转矢量**

```python
import sys; sys.path.insert(0, "scripts")
import ai_kit as G, raster_trace as RT

layers, info = RT.trace_image("input.png", n_colors=8, ocr=True)
print(info)                                     # colors / shapes / points / ocr_words
G.emit_jsx(layers, "out.ai", 1190.55, 841.89,   # A4 画板
           jsx_path="out.jsx")
# 然后： python scripts/run_ai_com.py out.jsx
```

**流程图**

```python
import sys; sys.path.insert(0, "scripts")
import ai_kit as G, scene_builders as SB

layers = SB.flowchart_layers("订单处理流程",
                             ["提交订单", "校验库存", "在线支付", "仓库发货"], cols=3)
G.emit_jsx(layers, "flow.ai", 1190.55, 841.89, jsx_path="flow.jsx")
```

## 自测

```bash
python selftest.py
```

不需要 Illustrator。它会真实执行：脚本编译检查、几何基元、JSX 发射（断言纯
ASCII 与占位符全部替换）、流程图生成、位图追迹；OCR 与 COM 相关用例在缺少
依赖时自动跳过。

## 质量验收标准（交付前逐条过）

1. **视觉保真**：渲染 `.ai` 预览与输入并排比对，扁平图要求色区还原 ≥95%、无大面积丢色
2. **可编辑性**：用 ExtendScript 重新打开枚举图层树，图层/组/路径/文字数量与命名符合预期，无空图层、无重复绘制
3. **几何质量**：无曲线打结 / 鸟嘴 / 螺旋扭曲；直线是直线、圆弧平滑闭合
4. **文字**：引擎 B 全部为可编辑 `textFrame`；引擎 A 取决于 OCR 环境
5. **规模 sanity**：路径数 >2000 或点数 >40000 触发粗化重试并告知
6. **画布完整**：元素都在画板内，无越界裁切，无坐标变换遗漏（页面 y 向下 / AI y 向上）

## 已知限制

1. 位图没有工程语义：原图层名、字体名、蒙版、智能对象不可恢复，结构是按颜色推断的
2. 照片转矢量为海报化艺术，不是照片级描摹
3. 相邻色块独立简化会产生亚像素缝，已用 0.75pt 同色描边弥合，放大 800% 仍可能看到
4. OCR 未命中时文字为矢量轮廓（字形在，文本属性无）；命中文字已做像素剔除，不会有重影
5. 流程图连线是蛇形布局 + 边缘锚点，非工业级自动布线；节点 >12 个建议调 `cols` / `start`
6. 追迹默认 900px 上限，超大源图细节按比例丢失；可用 `max_dim` 放宽（代价是路径数增长）

## 目录

```text
scripts/ai_kit.py           几何基元 + Transform + JSX 发射器（纯 Python）
scripts/raster_trace.py     位图量化 / 边界追踪 / 可选 OCR → LAYERS
scripts/scene_builders.py   流程图等场景构建器
scripts/example_mindmap.py  最小端到端示例（树状图）
scripts/run_ai_com.py       pywin32 COM 驱动 Illustrator 执行 jsx
references/pitfalls.md      15 条实测铁律（手柄映射 / CORNER / ASCII / 文档占用…）
selftest.py                 不需要 Illustrator 的自测
```

## 相关仓库

- [ae-mg-animation-kit](https://github.com/SJLH2004/ae-mg-animation-kit) —— After Effects 侧的 MG 动画生产线
- [video-score-composer](https://github.com/SJLH2004/video-score-composer) —— 跟画面运动对齐的原创配乐

## 媒体 / 字体依赖

- 仓库**不包含**任何字体、图片、模型或音频素材
- 文字识别（可选 OCR）依赖本机安装的 [Tesseract](https://github.com/tesseract-ocr/tesseract)（Apache-2.0），未随仓库分发
- 生成的 `.ai` 使用本机已安装字体（宋体 / 华文中宋 / 黑体等 Windows 系统字体随系统授权，不可再分发）
- 位图输入由用户提供

## 许可

MIT —— 见 [LICENSE](LICENSE)。
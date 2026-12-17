---
title: AI 矢量化工程工具包
summary: 位图（PNG/JPG）→ 可编辑 Illustrator 原生 .ai；自然语言描述 → .ai。两条引擎：位图追踪 raster_trace / 场景生成 ai_kit+scene_builders；输出原生路径与文字、分层命名、可单独编辑。
read_when:
  - 位图转 .ai / 矢量化 / 可编辑
  - 文字描述生成流程图 / 思维导图 / 图标 / 图表 / 名片 .ai
  - 要求分层分组、可单独编辑、不是位图
---

# illustrator-vector-kit

生成 **Illustrator 原生 .ai 工程文件**：原生路径/文字/编组、分层命名、可单独选中编辑；PDF 兼容，AI/PS 均可打开。

## 能力边界（先读，别接超出范围的活）

| 能做 ✅ | 勉强 ⚠️ | 做不到 ❌ |
|---|---|---|
| 平面色块（图标/logo/几何/扁平插画，≤16 色最佳） | 渐变/阴影/纹理 → 色阶近似（海报化） | 照片级还原 |
| 线稿/示意图/扁平图表 | 文字 → 优先 OCR 成可编辑文本，否则成矢量轮廓 | 恢复原图层名/智能对象/蒙版等元数据 |
| 流程图/思维导图/图标/图表/地图（生成式） | 细纹 <2px 会丢 | 全自动连接线布线（蛇形布局近似） |

判定口诀：颜色少、形状平、文字少 → 好；色多/渐变/纹理 → 降级预警；照片 → 明确告知是海报化。

## 两引擎

- **A 位图转矢量**：`raster_trace.trace_image(path, n_colors=12, tol=1.6, max_dim=900, ocr=True)` → 每个量化色一个命名图层；OCR 命中 → 可编辑 `textFrame`
- **B 自然语言生成**：Agent 把描述解析成场景规格 → `scene_builders`（`flowchart_layers` 蛇形 / 思维导图锥形 / `svg_snippet_to_shapes` / 自由拼装 rect·rrect·ellipse·taper·tri·line + 文字）

## 五步工作流

1. 几何：A 跑 `trace_image()`；B 解析描述 → 选构建器 → 生成 LAYERS
2. 文档树：`LAYERS = [{'layer','board','groups'}]`（组可嵌套 `ai_kit.group`）
3. 发射：`ai_kit.emit_jsx(...)` → 纯 ASCII JSX
4. 执行：`python scripts/run_ai_com.py xxx.jsx`（pywin32 COM，AI 2023）
5. 验收：pypdfium2 渲预览目检 + ExtendScript 枚举图层树

## 验收要点

视觉还原 ≥95%（A）；可编辑性：layers/groups/paths/texts 数量与命名符合预期，**无空图层、无重复绘制**；几何无打结/鸟嘴/螺旋；B 文字全 `textFrame`；路径 >2000 或点 >40000 触发粗化重试；元素全在画板内（页面 y 向下 / AI y 向上）。

## 读什么（按需）

| 文件 | 什么时候读 |
|---|---|
| `references/pitfalls.md` | **动手前必读**：手柄映射、CORNER、ASCII、文档占用、OCR 重影等 14 条铁律 |
| `scripts/example_mindmap.py` | 示例：思维导图（锥形枝条） |
| `scripts/scene_builders.py` | 流程图构建器（蛇形布局） |

## 环境

Windows + Illustrator 2023（27.3.1）`Illustrator.Application`，唯一 COM 通道 pywin32（PowerShell/cscript 会被拦）；依赖 numpy + PIL + pypdfium2（预览）。OCR 可选：tesseract + pytesseract，`raster_trace._resolve_tesseract()` 按 `TESSERACT_CMD → Program Files → PATH` 查找（实际位置建议用 `TESSERACT_CMD` 指定）。

OCR 管线：正色 + 反色两遍 → 词盒按视觉行分组 → 文字原色回填 → 命中像素从轮廓追踪中剔除。低对比小字可能被并入底色 —— 提高 `n_colors` 可缓解。

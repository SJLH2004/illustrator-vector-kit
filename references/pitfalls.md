# 踩坑清单（每条都在真实项目里验证过）

生成 Illustrator 原生 .ai 时，以下问题全部实际踩过。改代码前先对照。

## 1. 贝塞尔手柄映射（最高频 bug）
- 锚点 k 的**入柄 = 到达它的那段曲线的 c2**（segs[k-1]），**出柄 = 离开它的那段曲线的 c1**（segs[k]）。取反 → 整条曲线螺旋扭转、中心圆变贝壳形。
- 闭合路径末段若终点回到起点：**丢弃重复的末锚点**，首锚点的入柄取末段 c2，否则闭合处出现缺口。
- 圆角矩形：每个锚点「入柄=进入边/弧的末端句柄，出柄=离开边/弧的起始句柄」。**交换两者 → 直边内凹成 S 形、圆弧收口交叉成"鸟嘴"**（用户截图里最典型的打结）。
- taper（锥形枝条）闭合直边两端点是**角点**，句柄必须回退到锚点自身，不能继承弧线的句柄。

## 2. pointType 必须 CORNER，不要 SMOOTH
SMOOTH 会让 AI **强制重算（对称化）手柄**，任何非对称曲线都会被扭变形。CORNER 同样完整保留贝塞尔句柄但不会重算。所有点一律 `PointType.CORNER`。

## 3. JSX 必须纯 ASCII
中文一律 `\uXXXX` 转义（如「未标题」= `\u672a\u6807\u9898`），发射后断言 `ord(c)<128`。DoJavaScript 对编码敏感。

## 4. COM 通道选择
- ✅ `python` + pywin32 `win32com.client.Dispatch("Illustrator.Application")` — 已验证可用
- ❌ PowerShell `New-Object -ComObject Illustrator.Application` — 被沙箱拦截（加了 `dangerouslyDisableSandbox` 也拦）
- ❌ `cscript //nologo xxx.vbs` — 被拦截

## 5. 文档占用冲突
前台开着刚生成的 .ai 时，脚本 `documents.add` 会报**「无法创建新插图」**。JSX 开头自动关闭名字以指定前缀开头的旧文档（只匹配本任务的产物前缀，不动用户自己开的文件）。

## 6. 文档预设多余画板
`addDocument("Print", preset)` 可能带出多个画板 → `while(doc.artboards.length>1)` 删到剩 1 个，再逐个 `artboards.add()` 设 `artboardRect = [x, 0, x+W, -H]`（注意 y 是负的，y 向上）。

## 7. 空默认图层
新建文档自带空「图层 1」，保存前要删掉（判空：无 group/path/text）。

## 8. 图层重复绘制
build 函数被调用两次、每次都往独立图层里画全图 → 内容重叠两份、组数量翻倍。每个元素只属于一个图层；用 `keep='bg'/'content'` 之类的过滤参数拆分时确保 build 结果只 append 一次。

## 9. pywin32 枚举不可靠
Python 端遍历 `doc.groupItems` / `layer.groupItems` 数量会错乱（返回非直接子级）。**验证分层结构必须走 `DoJavaScript` 用 ExtendScript 遍历**图层树并返回字符串。

## 10. SVG → AI 转换
- y 轴翻转在 Python 端做：`ai_y = -page_y * scale`；文字基线换算 `y_top = 0.85*size_ai - baseline_ai`。
- stroke-width 缩放用 `min(sx, sy)`，避免横纵比不同导致笔画粗细失真。
- SVG `A` 弧命令转三次贝塞尔（arc_to_beziers），大弧/扫旗标决定分段方向。
- Q 二次曲线升三次：`c1 = p0 + 2/3*(ctrl-p0)`，`c2 = p1 + 2/3*(ctrl-p1)`。
- 预览验证用 pypdfium2 直接渲染保存出的 .ai（PDF 兼容格式），逐画板出 PNG 检查。

## 11. 字体
`app.textFonts.getByName` 用**无空格的 PostScript 名**（`MicrosoftYaHei`、`STXaiti`→`STKaiti`），找不到就按候选列表降级，失败不抛错。中文楷/行楷在中文 Windows 上有 STKaiti/KaiTi 兜底。

## 12. StrokeCap/StrokeJoin 枚举名
老版本 COM 枚举名可能不一致（如 `StrokeJoin`）→ 包 try/catch，catch 里用数字兜底（ROUNDJOIN=1）。

## 13. 位图追踪（raster_trace.py 专属）
- 量化色区**互斥划分**整幅图 → 每色一层、任意 z 序都能精确还原，不需要 compound path。**只发射外轮廓**（有向边界、内部在左约定下 shoelace 面积 < 0 的环），洞环跳过——洞就是别的颜色的区域，由那些颜色自己的外轮廓填。
- 边界追踪用「网格边差分→有向段→链成环」：横边/竖边的行走方向必须按「内部在左」约定推导，方向错了环就不闭合或内外颠倒。
- 相邻色区独立简化边界会产生亚像素缝 → 每个形状加 0.75pt 同色描边弥合。
- 追迹前先降采样（max_dim=900），坐标换算记录 scale，否则大图路径数爆炸。
- 面积 <4px² 的碎环直接丢弃（抗锯齿噪点）。

## 14. 构建器坐标系（scene_builders 专属）
构建器一律在**页面空间**（y 向下）生成几何，最后必须统一过 `G.Transform` 翻到 AI 空间（y 向上）——忘变换 = 画面全空白（元素在画板外）。文字走 `T.text()`（基线换算内置）。

## 15. OCR 文字可编辑化（2026-12-01 实测沉淀）
- **重影是头号坑**：OCR 命中后若不剔除原文字像素，可编辑文本和追踪轮廓叠加错位。剔除必须**按颜色门控**（只剔盒内接近文字色的像素），整个矩形盒剔除会切伤邻近彩色形状。
- **文字色判定**：盒内主色 ≠ 文字色（白字在蓝底时蓝才是主色）。正确做法：盒**周长**最常见色 = 背景色，盒内与背景色差 >90 的像素中最常见色 = 文字色。
- **CJK 字顶会高出 OCR 盒**：盒顶余量要 ×2（pad=10 时顶部留 20px），否则字形顶部残留孤线条碎片；因为剔除是颜色门控的，余量放大不伤邻近形状。
- **词盒高度参差导致字号乱**：必须按视觉行分组（y 中心距 < 0.6×行高归一行），同行共基线（bottom）+ 字号取行高中位数。
- **正色+反色两遍识别**：tesseract 默认只认深字浅底，白字深底要 255-arr 反色再跑一遍，词盒去重（x、y 都差 >8px 才保留）。
- **安装与路径**：用官方安装包（Windows 常用 UB-Mannheim 发行版），验证 `tesseract --version`；不想装在默认位置就设 `TESSERACT_CMD` 指向可执行文件。注意 NSIS 安装器的 `/D=` 参数在提权重启后可能失效，迁目录要迁移后重新验证。
- **语言包下载**：raw.githubusercontent 可能不可达；**codeload.github.com 的整仓 zip 最稳**（tessdata_fast 全仓约 351MB，解出 `chi_sim.traineddata` 约 2.4MB）。
- **pip 多解释器**：`pip` 与 `python` 可能指向不同环境 → 统一用 `python -m pip install`。

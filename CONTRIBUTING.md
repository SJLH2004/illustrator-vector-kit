# Contributing

欢迎 issue 和 PR，尤其是：

- **新的踩坑条目。** 症状 / 根因 / 修法三段式，进 `references/pitfalls.md`。
  这个仓库最有价值的部分就是这份清单。
- **新的场景构建器。** 在 `scene_builders.py` 加一个 `xxx_layers()`，返回 ai_kit 的
  `LAYERS` 结构即可（页面空间 y 向下，最后统一过 `G.Transform`）。
- **其它 Illustrator 版本的行为差异。** 目前只在 2023 (27.3.1) / Windows 实测过，
  标注版本提 PR。

## 提交前

```bash
python selftest.py
```

不需要 Illustrator，安装 `numpy` + `Pillow` 即可。OCR 用例在没有
`pytesseract` + `tesseract` 时会自动跳过。

## 约定

1. **JSX 必须纯 ASCII。** 中文一律 `\uXXXX` 转义，`emit_jsx()` 末尾有断言兜底。
2. **坐标只在一个地方翻。** 构建器在页面空间（y 向下）生成几何，由 `G.Transform`
   统一翻到 AI 空间（y 向上）；不要在构建器里手动翻。
3. **所有点用 `PointType.CORNER`。** `SMOOTH` 会让 Illustrator 重算手柄、把非对称曲线扭变形。
4. **验证分层必须走 ExtendScript。** Python 端遍历 `groupItems` 数量不可靠。

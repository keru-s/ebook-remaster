# 图稿与公式

逐页建立图号、原页、裁框、标签、成品资源名的对应关系。裁框取 raw 下的页面像素，顺序为左、上、右、下。文件放在 WORK/assets，文件名用英数字、下划线或连字符，扩展名用 jpg、png、svg。

```sh
book art "$WORK/raw/p00012.png" "$WORK/assets/photo.png" --crop 80 300 910 840
book art "$WORK/raw/p00016.png" "$WORK/assets/map.svg" --crop 80 300 910 840 --mode trace
book art "$WORK/diagram-source.svg" "$WORK/assets/diagram.svg" --mode outline
```

- 照片、灰阶和彩插保留连续色调。线稿纸色不匀可用 clean 输出 PNG。trace 是黑白描摹，适合轮廓清楚的简单线稿。对照原图看细线、灰色轨迹和封闭区域，描摹不清时回到原照。
- 结构图、坐标图和模糊示意图按原意重新编写 SVG。先核对节点、箭头起止与方向、轴和单位，再检查曲线与图例。保留无数据的示意性质。面板太密时按原顺序拆分，给每幅图写 alt 和图注。第三方彩图按图号和内容核对，缺图从原件补。
- SVG 用 viewBox、基本图元和独立 path，箭头用 polygon。文字用单行 text，明确数值 x、y、font-size，可设 text-anchor="middle"。用 outline 将简单横排标签转成字形轮廓，可用 `--font "字体路径#序号"` 指定字体。复杂排字在绘图软件中展开。成品使用白底，避免阅读器忽略 use 引用或深色模式吞线。用成品核对所有图内字，超出支持范围的 SVG 改为独立路径或高清 PNG。
- 正文变量与简单上下标用 i、sup、sub。分式、根式、方程组和长推导按原页重排为独立矢量图或高清图，另给可读说明，按等号或推导步骤分行。核对负号、小数点、指数、分母范围与方程编号。多列表格优先用 table、th、td，窄屏溢出时按列组拆开并重复表头。

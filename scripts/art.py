"""Line-art processing, portable vector labels, and an original jacket template."""

import io
import math
import re
import shutil
import subprocess
from pathlib import Path

from common import check, xml
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from lxml import etree as E
from PIL import Image, ImageDraw, ImageFont, ImageOps

SVG = "{http://www.w3.org/2000/svg}"


def font_file(choice):
    if choice:
        path, _, index = choice.partition("#")
        return path, int(index or 0)
    if shutil.which("fc-match"):
        match = subprocess.check_output(["fc-match", "-f", "%{file}#%{index}", ":lang=zh-cn"], text=True)
        if match:
            return font_file(match)
    for path in [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]:
        if Path(path).is_file():
            return path, 0
    raise ValueError("请用 --font 指定中文字体，或用 --cover 提供封面")


def inspect_svg(data, editing=False):
    root = xml(data)
    check(root.tag == SVG + "svg", "缺少 SVG 命名空间")
    allowed = {
        "svg",
        "g",
        "title",
        "desc",
        "path",
        "polygon",
        "polyline",
        "rect",
        "ellipse",
        "circle",
        "line",
    }
    if editing:
        allowed.add("text")
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        check(
            el.tag.startswith(SVG) and E.QName(el).localname in allowed,
            f"请把 {el.tag} 展开为独立路径，或提供清晰 PNG",
        )
        for k, v in el.attrib.items():
            check(
                E.QName(k).localname.lower() not in {"href", "style", "src", "base"}
                and not k.lower().startswith("on")
                and not re.search(r"url\s*\(", v, re.IGNORECASE),
                "SVG 中存在外部引用或样式",
            )
    if not root.get("viewBox"):
        w, h = [float(root.get(x, "0").removesuffix("px")) for x in ("width", "height")]
        check(min(w, h) > 0, "SVG 缺少尺寸")
        root.set("viewBox", f"0 0 {w} {h}")
    if not editing:
        x, y, w, h = map(float, root.get("viewBox").replace(",", " ").split())
        check(w > 0 and h > 0, "SVG viewBox 无效")
        root.insert(
            0,
            E.Element(
                SVG + "rect",
                x=str(x),
                y=str(y),
                width=str(w),
                height=str(h),
                fill="white",
                stroke="none",
            ),
        )
    return root


def outline(data, choice):
    root = inspect_svg(data, True)
    file, index = font_file(choice)
    font = TTFont(file, fontNumber=index)
    glyphs = font.getGlyphSet()
    lookup = font.getBestCmap()
    for label in root.findall(".//" + SVG + "text"):
        check(not len(label) and "font-size" in label.attrib, "每个 text 需明确字号、单行纯文本")
        bx, by = [float(label.get(k, "0")) for k in ("x", "y")]
        scale = float(label.get("font-size").removesuffix("px")) / font["head"].unitsPerEm
        letters = []
        for c in label.text or "":
            check(ord(c) in lookup, f"字体缺字 {c}")
            letters.append(glyphs[lookup[ord(c)]])
        width = sum(g.width for g in letters) * scale
        bx -= width * {"middle": 0.5, "start": 0, "end": 1}[label.get("text-anchor", "start")]
        group = E.Element(SVG + "g")
        for k in ("fill", "transform", "opacity", "id"):
            if k in label.attrib:
                group.set(k, label.get(k))
        for glyph in letters:
            pen = SVGPathPen(glyphs)
            glyph.draw(pen)
            if pen.getCommands():
                E.SubElement(
                    group,
                    SVG + "path",
                    d=pen.getCommands(),
                    transform=f"translate({bx:.5f} {by}) scale({scale} {-scale})",
                )
            bx += glyph.width * scale
        label.getparent().replace(label, group)
    return E.tostring(root, encoding="utf-8")


def process(args):
    check(not args.output.exists(), "请为新图指定独立文件名")
    vector = args.mode in {"trace", "outline"}
    check(args.output.suffix.lower() == (".svg" if vector else ".png"), "矢量输出用 .svg，位图用 .png")
    if args.mode == "outline":
        data = outline(args.source.read_bytes(), args.font)
    else:
        image = ImageOps.exif_transpose(Image.open(args.source)).convert("RGB")
        if args.crop:
            x, y, r, b = args.crop
            check(0 <= x < r <= image.width and 0 <= y < b <= image.height, "裁图坐标越界")
            image = image.crop(args.crop)
        if args.mode != "crop":
            import cv2
            import numpy as np

            gray = np.asarray(image.convert("L"))
            paper = cv2.morphologyEx(
                gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
            )
            flat = cv2.divide(gray, cv2.GaussianBlur(paper, (17, 17), 5), scale=255)
            image = ImageOps.autocontrast(Image.fromarray(flat), cutoff=(0.2, 1))
        buf = io.BytesIO()
        image.save(buf, "PNG")
        data = buf.getvalue()
        if vector:
            import vtracer

            data = vtracer.convert_bytes(data, vtracer.Config.bw()).encode()
    if vector:
        root = inspect_svg(data)
        check(len(root) > 1, "空白矢量图")
        data = E.tostring(root, encoding="utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as out:
        out.write(data)


def cover(meta, args):
    if args.cover:
        image = ImageOps.exif_transpose(Image.open(args.cover)).convert("RGB")
        check(abs(image.width / image.height - 2 / 3) < 0.015, "请提供 2:3 封面，避免裁掉文字")
        image.thumbnail((2400, 3600))
    else:
        path, index = font_file(args.font)
        chars = TTFont(path, fontNumber=index).getBestCmap()
        missing = {c for c in meta["title"] + meta["author"] if ord(c) not in chars and not c.isspace()}
        check(not missing, f"封面字体缺字 {missing}，请指定 --font")
        image = Image.new("RGB", (1600, 2400), "#112e36")
        d = ImageDraw.Draw(image)
        ink = "#fbefcf"
        gold = "#e4aa69"
        d.line((134, 153, 1466, 153), fill=gold, width=4)
        d.line((134, 174, 1466, 174), fill=gold, width=1)
        d.ellipse((1070, 1370, 1330, 1630), fill="#e0714e")
        for i in range(64):
            pts = [
                (
                    x,
                    round(
                        1820
                        + 11 * i
                        + 185 * math.sin(x / 338 + i * 0.04)
                        + 92 * math.cos(x / 202 - i * 0.018)
                    ),
                )
                for x in range(-5, 1610, 5)
            ]
            d.line(pts, fill=gold if i % 6 == 0 else "#6caaa2", width=3)

        def label(value, top, limit, max_size, color):
            if not value:
                return
            for size in range(max_size, 24, -3):
                font = ImageFont.truetype(path, size, index)
                lines = []
                for c in value:
                    if not lines or d.textlength(lines[-1] + c, font) > 1310:
                        lines.append("")
                    lines[-1] += c
                if len(lines) > 1 and len(lines[-1]) <= 2 and size > 120:
                    continue
                if len(lines) * size * 1.26 <= limit:
                    for i, line in enumerate(lines):
                        d.text((130, top + i * size * 1.26), line, font=font, anchor="lt", fill=color)
                    return
            raise ValueError("请为长书名或长署名另制封面")

        label(meta["title"], 325, 710, 185, ink)
        label(meta["author"], 1100, 230, 57, gold)
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=94, optimize=True)
    return buf.getvalue()

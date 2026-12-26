"""Read local sources into editable XHTML, with page evidence kept separately."""

import io
import posixpath
import re
import shutil
import zipfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pymupdf as fitz
from common import ATTRS, TAGS, check, clean, inside, part, save, sha, text, xml
from lxml import etree as E
from lxml import html
from opencc import OpenCC
from PIL import Image, ImageOps

CC = OpenCC("t2s")
IMAGES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
HEAD = re.compile(
    r"^(?:第[零〇一二三四五六七八九十百千万两\d]+[章节篇部卷回]|[序跋]|前言|后记|附录|引言|目录)"
)


def numbers(spec, total):
    if not spec:
        return list(range(1, total + 1))
    out = set()
    for interval in spec.split(","):
        a, _, b = interval.partition("-")
        check(1 <= int(a) <= int(b or a) <= total, f"页码超出 1–{total}")
        out.update(range(int(a), int(b or a) + 1))
    return sorted(out)


def key(n):
    return f"p{n:05}"


def record(args, name, root, origin, issues, rows=None):
    work = args.work
    raw = E.tostring(root, encoding="utf8")
    (work / "raw" / f"{name}.xhtml").write_bytes(raw)
    if rows is not None:
        save(work / "raw" / (name + ".json"), rows)
    for el in root.iter():
        for field in ("text", "tail"):
            value = getattr(el, field)
            if value and not args.keep_script:
                setattr(el, field, CC.convert(value))
        for att in ("alt", "title"):
            if att in el.attrib and not args.keep_script:
                el.set(att, CC.convert(el.get(att)))
    if not text(root) and not root.findall(".//img"):
        issues.append("空白或漏识")
    part(work, name).write_bytes(E.tostring(root, encoding="utf8"))
    args.entries[name] = {
        "source": origin,
        "issues": issues,
        "review": "",
        "figures": len(root.findall(".//img")),
    }


def paragraph(root, value):
    if value.strip():
        el = E.SubElement(root, "h2" if len(value) < 55 and HEAD.match(CC.convert(value)) else "p")
        el.text = value.strip()
        el.tail = "\n"


@lru_cache
def engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1, text_score=0.3)


def recognize(image):
    import numpy as np

    found, _ = engine()(np.asarray(image)[:, :, ::-1].copy())
    rows = []
    for box, word, score in found or []:
        xs, ys = zip(*box)
        rows.append(
            {
                "box": list(map(round, (min(xs), min(ys), max(xs), max(ys)))),
                "text": clean(word),
                "score": round(float(score), 3),
            }
        )
    return rows


def order(rows, vertical, bands=None):
    if bands:
        import bisect

        groups = [[] for _ in range(len(bands) + 1)]
        for r in rows:
            groups[bisect.bisect(sorted(bands), sum(r["box"][1::2]) / 2)].append(r)
        return [r for g in groups for r in order(g, vertical)]
    # Sort fragments within a column or line, allowing for mild photo skew.
    main, other = (0, 1) if vertical else (1, 0)
    limit = 0
    groups = []
    for row in sorted(rows, key=lambda r: sum(r["box"][main::2])):
        a, b = row["box"][main::2]
        if not groups or (a + b) / 2 > limit:
            groups.append([])
            limit = b
        groups[-1].append(row)
    if vertical:
        groups.reverse()
    return [r for group in groups for r in sorted(group, key=lambda r: r["box"][other])]


def join_lines(root, rows):
    buf = ""
    for row in rows:
        word = row["text"].strip()
        if not word:
            continue
        if "img" in row:
            paragraph(root, buf)
            buf = ""
            E.SubElement(root, "img", src=row["img"], alt="").tail = "\n"
        elif len(word) < 55 and HEAD.match(CC.convert(word)):
            paragraph(root, buf)
            paragraph(root, word)
            buf = ""
        else:
            if re.search(r"[a-zA-Z0-9]$", buf) and re.match("[a-zA-Z0-9]", word):
                buf += " "
            buf += word
            if re.search(r"[。！？!?…][”」』）]?$", buf) or len(buf) > 650:
                paragraph(root, buf)
                buf = ""
    paragraph(root, buf)


def scans(args, src):
    is_pdf = src.suffix.lower() == ".pdf" and src.is_file()
    if is_pdf:
        doc = fitz.open(src)
        check(not doc.needs_pass, "请提供可读取的 PDF")
        total = len(doc)
    else:
        files = (
            sorted(
                (p for p in src.iterdir() if p.suffix.lower() in IMAGES and p.is_file()),
                key=lambda p: re.sub(r"\d+", lambda m: m[0].zfill(12), p.name),
            )
            if src.is_dir()
            else [src]
        )
        total = len(files)
    check(total, "无可用页面")
    args.total = total
    for n in numbers(args.pages, total):
        page = doc[n - 1] if is_pdf else None
        if page is not None:
            scale = min(args.dpi / 72, 4200 / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        else:
            with Image.open(files[n - 1]) as original:
                check(getattr(original, "n_frames", 1) == 1, "请先拆分多帧图片")
                im = ImageOps.exif_transpose(original).convert("RGB")
        w, h = im.size
        halves = {
            "single": [("", 0, w)],
            "rtl": [("a", w // 2, w), ("b", 0, w // 2)],
            "ltr": [("a", 0, w // 2), ("b", w // 2, w)],
        }
        for suffix, x, right in halves[args.spread]:
            name = key(n) + suffix
            image = im.crop((x, 0, right, h))
            image.save(args.work / "raw" / (name + ".png"))
            issues = []
            bands = [h * v for v in args.bands or []]
            rows = []
            if page is not None and args.ocr != "always" and not page.rotation:
                for block in page.get_text(
                    "dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
                )["blocks"]:
                    for line in block.get("lines", []):
                        box = [round(v * scale) for v in line["bbox"]]
                        if x <= (box[0] + box[2]) / 2 < right:
                            box[0] -= x
                            box[2] -= x
                            rows.append(
                                {
                                    "box": box,
                                    "text": clean("".join(s["text"] for s in line["spans"])),
                                    "score": None,
                                }
                            )
            content = "".join(r["text"] for r in rows).strip()
            scan = args.ocr == "always" or (
                args.ocr == "auto" and (len(content) < 12 or "�" in content or page is None)
            )
            if scan:
                rows = recognize(image)
                if args.cross:
                    alt = recognize(ImageOps.autocontrast(image.convert("L")).convert("RGB"))
                    save(args.work / "raw" / (name + ".alt.json"), order(alt, args.vertical, bands))
                issues.append("核对扫描件的插图、公式及漏行")
            elif page is not None:
                for i, info in enumerate(page.get_image_info()):
                    rect = fitz.Rect(info["bbox"]) * page.rotation_matrix
                    box = [round(v * scale) for v in rect]
                    if x <= (box[0] + box[2]) / 2 < right:
                        if rect.get_area() > 0.8 * page.rect.get_area():
                            issues.append("整页底图，核对内嵌图文")
                            continue
                        box[0] -= x
                        box[2] -= x
                        filename = f"assets/{name}-{i}.png"
                        image.crop(box).save(args.work / filename)
                        rows.append({"box": box, "text": "[图]", "score": None, "img": filename})
            rows = order(rows, args.vertical, bands)
            low = [i + 1 for i, r in enumerate(rows) if r["score"] is not None and r["score"] < 0.9]
            if low:
                issues.append(f"低置信行 {low}")
            root = E.Element("section", id=name)
            join_lines(root, rows)
            record(
                args,
                name,
                root,
                f"{src.name if is_pdf else files[n - 1].name}#{n}{suffix}",
                issues,
                rows,
            )
            print(name, "OCR" if scan else "PDF", len(rows), flush=True)
    if is_pdf:
        doc.close()


def resolve(base, url):
    ref = urlsplit(url)
    check(not ref.scheme and not ref.netloc, f"外部资源 {url}")
    path = (
        posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(ref.path)))
        if ref.path
        else base
    )
    check(not path.startswith(("../", "/")), f"资源越界 {path}")
    return path, unquote(ref.fragment)


def normalize(args, paths, fetch, covers=(), navs=()):
    ids = {p: key(i) for i, p in enumerate(paths, 1)}
    anchors = {}
    assets = {}

    def target(p, frag):
        if not frag:
            return ids[p]
        return anchors.setdefault((p, frag), f"{ids[p]}-a{len(anchors) + 1}")

    args.total = len(paths)
    for p in paths:
        name = ids[p]
        problems = []
        data = fetch(p)
        if p.endswith(".html"):
            doc = html.document_fromstring(data, parser=html.HTMLParser(encoding="utf-8"))
        else:
            doc = xml(data)
        generated_nav = bool(doc.xpath('//*[@id="book-toc"]'))
        # Preserve inline paths before removing the input document namespaces.
        inline = {}
        for svg in doc.findall(".//{http://www.w3.org/2000/svg}svg"):
            if svg.find(".//{*}image") is not None:
                continue
            ref = f"assets/inline-{name}-{len(inline) + 1}.svg"
            (args.work / ref).write_bytes(E.tostring(svg, encoding="utf-8", with_tail=False))
            anchor = svg.get("id")
            svg.clear(keep_tail=True)
            svg.tag = "img"
            svg.set("src", ref)
            if anchor:
                svg.set("id", anchor)
            inline[svg] = ref
            problems.append("核对内联图与公式位置 " + ref)
        for el in doc.iter():
            if isinstance(el.tag, str):
                el.tag = el.tag.split("}")[-1].split(":")[-1].lower()
        body = doc.find("body")
        check(body is not None, f"{p} 缺少 body")
        root = E.Element("section", id=name)
        root.append(body)
        E.strip_elements(root, "script", "style", "iframe", "object", "noscript", with_tail=False)
        E.strip_tags(root, E.Comment)
        for el in list(body.iter()):
            if not isinstance(el.tag, str):
                continue
            if el.tag == "li" and el.getparent().tag != "ol":
                el.attrib.pop("value", None)
            if el.tag == "nav":
                el.tag = "div"
            if el.tag == "pagebreak":
                el.tag = "hr"
            if el.tag == "svg":
                links = el.xpath('.//image/@*[local-name()="href"]')
                if len(links) == 1 and not el.xpath(".//path|.//text"):
                    el.clear(keep_tail=True)
                    el.tag = "img"
                    el.set("src", links[0])
                else:
                    problems.append("内联 SVG 需从原件复原")
            if el.tag == "math":
                problems.append("MathML 需核回原式")
            if el.tag not in TAGS:
                if el.tag not in {"body", "font", "center", "big", "tt"}:
                    problems.append("特殊标签 " + el.tag)
                el.tag = "div" if el.tag in ("body", "center") else "span"
            old = el.get("id") or el.get("name")
            for k in list(el.attrib):
                if k not in ATTRS or k in {"class", "dir"}:
                    del el.attrib[k]
            if old:
                el.set("id", target(p, old))
            if "href" in el.attrib:
                link = el.attrib.pop("href")
                if link.startswith(("https://", "http://", "mailto:")):
                    el.set("href", link)
                else:
                    dest, frag = resolve(p, link)
                    if dest in ids:
                        el.set("href", "#" + target(dest, frag))
                    else:
                        problems.append("核对非正文链接 " + link)
            if el in inline:
                el.set("alt", "")
                continue
            if el.tag == "img":
                orig, _ = resolve(p, el.get("src", ""))
                if orig not in assets:
                    blob = fetch(orig)
                    base = f"assets/i{len(assets) + 1:05}"
                    if orig.lower().endswith(".svg"):
                        dest = base + ".svg"
                        (args.work / dest).write_bytes(blob)
                    else:
                        with Image.open(io.BytesIO(blob)) as im:
                            dest = base + (".jpg" if im.format == "JPEG" else ".png")
                            if im.format in {"JPEG", "PNG"}:
                                (args.work / dest).write_bytes(blob)
                            else:
                                im.save(args.work / dest)
                    assets[orig] = dest
                el.set("src", assets[orig])
                el.set("alt", el.get("alt", ""))
        for node in root.iter("p"):
            if node.find("img") is not None and not text(node):
                node.set("class", "plate")
        E.cleanup_namespaces(root)
        record(args, name, root, p, sorted(set(problems)))
        # Suppress only a declared, image-only cover or plain generated navigation.
        # Keep the raw original and all anchors, including targets of backlinks.
        imgs = root.findall(".//img")
        is_cover = (
            p == paths[0]
            and not text(root)
            and len(imgs) == 1
            and any(assets.get(c) == imgs[0].get("src") for c in covers)
        )
        simple_nav = (
            p in navs
            and generated_nav
            and root.find(".//ol") is not None
            and all(
                e.tag in {"section", "div", "h1", "h2", "ol", "li", "a", "span"}
                and (e.tag in {"h1", "h2", "a", "span"} or not (e.text or "").strip())
                and not (e.tail or "").strip()
                for e in root.iter()
            )
        )
        if is_cover or simple_nav:
            empty = E.Element("section", id=name)
            for anchor in root.xpath(".//*[@id]/@id"):
                E.SubElement(empty, "span", id=anchor)
            part(args.work, name).write_bytes(E.tostring(empty, encoding="utf-8"))
            args.entries[name]["issues"].append(
                "已替换原封面，核对 raw" if is_cover else "已重建目录，按 raw 核回标题、链接和层级"
            )
    save(args.work / "raw" / "assets.json", assets)


def import_book(args, src):
    ext = src.suffix.lower()
    if src.is_dir() or ext in IMAGES | {".pdf"}:
        scans(args, src)
    elif ext == ".epub":
        with zipfile.ZipFile(src) as z:
            container = xml(z.read("META-INF/container.xml"))
            opf = container.find(".//{*}rootfile").get("full-path")
            package = xml(z.read(opf))
            items = {
                el.get("id"): resolve(opf, el.get("href"))[0]
                for el in package.findall(".//{*}manifest/{*}item")
            }
            paths = [items[el.get("idref")] for el in package.findall(".//{*}spine/{*}itemref")]
            check(paths and len(set(paths)) == len(paths), "请先核对重复或缺失的 spine")

            def marked(prop):
                return {
                    items[el.get("id")]
                    for el in package.findall(".//{*}manifest/{*}item")
                    if prop in el.get("properties", "").split()
                }

            normalize(args, paths, z.read, marked("cover-image"), marked("nav"))
    elif ext in {".mobi", ".azw3"}:
        import mobi

        folder, book = mobi.extract(str(src))
        try:
            if book.endswith(".html"):
                normalize(args, [Path(book).name], lambda p: inside(Path(book).parent, p).read_bytes())
            else:
                import_book(args, Path(book))
        finally:
            shutil.rmtree(folder)
    elif ext == ".txt":
        root = E.Element("section", id=key(1))
        for line in src.read_text(encoding="utf-8-sig").splitlines():
            paragraph(root, clean(line))
        args.total = 1
        record(args, key(1), root, src.name, [])
    else:
        raise ValueError("请先转换为 PDF、EPUB、MOBI、AZW3、UTF-8 TXT 或图片目录")


def fingerprint(src):
    return (
        {p.name: sha(p) for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGES}
        if src.is_dir()
        else sha(src)
    )


def ingest(args):
    src = args.source.resolve(strict=True)
    check(not args.work.exists(), "请使用新的工作目录，保留已有校订")
    check(not src.is_dir() or not args.work.resolve().is_relative_to(src), "工作目录应独立于图源目录")
    for d in ("raw", "draft", "assets"):
        (args.work / d).mkdir(parents=True)
    args.entries = {}
    digest = fingerprint(src)
    import_book(args, src)
    save(args.work / "raw" / "order.json", list(args.entries))
    check(fingerprint(src) == digest, "输入有变化，请核对原件")
    save(
        args.work / "book.json",
        {
            "title": args.title,
            "author": args.author,
            "lang": args.lang,
            "source": str(src),
            "sha256": digest,
            "total": args.total,
            "keep_script": args.keep_script,
            "selected": args.pages,
            "units": args.entries,
        },
    )

"""Build a reflowable EPUB and a paginated PDF from the same reviewed XHTML."""

import io
import re
import subprocess
import tempfile
import uuid
import zipfile
from copy import deepcopy
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from art import cover, inspect_svg
from common import ATTRS, TAGS, check, inside, save, slug, text
from lxml import etree as E
from PIL import Image
from proof import audit, original

HERE = Path(__file__).resolve().parent
CSS = (HERE / "reader.css").read_text(encoding="utf8")
NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
MIME = {
    "svg": "image/svg+xml",
    "jpg": "image/jpeg",
    "png": "image/png",
    "xhtml": "application/xhtml+xml",
    "css": "text/css",
}
CONTAINER = b'<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'


def serialize(el):
    return E.tostring(el, encoding="unicode")


def page(meta, content, cls=""):
    title = escape(meta["title"])
    lang = escape(meta["lang"])
    return f'''<!DOCTYPE html><html {NS} lang="{lang}" xml:lang="{lang}"><head><title>{title}</title>
<link rel="stylesheet" href="reader.css" type="text/css"/></head><body class="{cls}">{content}</body></html>'''.encode()


def image(work, src, side):
    check(
        re.fullmatch(r"assets/[a-zA-Z0-9_-]+\.(svg|jpg|png)", src),
        f"图片路径请用 assets/英文编号.扩展名 {src}",
    )
    f = inside(work / "assets", src[7:])
    data = f.read_bytes()
    if src.endswith(".svg"):
        return E.tostring(inspect_svg(data), encoding="utf-8")
    with Image.open(io.BytesIO(data)) as im:
        check(im.format == ("JPEG" if src.endswith(".jpg") else "PNG"), "图片格式与扩展名不符")
        if side and im.format == "JPEG" and max(im.size) > side:
            im.thumbnail((side, side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.convert("RGB").save(out, "JPEG", quality=78, optimize=True)
            return out.getvalue()
        im.verify()
    return data


def contents(meta, docs, args):
    ids = {}
    headings = []
    assets = {}
    chunks = []
    links = []
    size = 0
    for name, root in docs.items():
        check(root.tag == "section" and root.get("id") == name, f"请保留 {name} 的 section 和 id")
        length = len(E.tostring(root, encoding="utf-8"))
        if not chunks or (
            (size + length > 120000 or root.find(".//h1") is not None)
            and any(text(r) or r.find(".//img") is not None for r in chunks[-1])
        ):
            chunks.append([])
            size = 0
        size += length
        chunks[-1].append(root)
        for el in root.iter():
            check(
                el.tag in TAGS and set(el.attrib) <= ATTRS,
                f"{name} 不支持的标签或属性 {el.tag} {el.attrib}",
            )
            if el.tag in ("h1", "h2", "h3") and text(el):
                if not el.get("id"):
                    el.set("id", "heading-" + str(len(headings) + 1))
                headings.append((int(el.tag[1]), el.get("id"), text(el)))
            if el.get("id") is not None:
                anchor = el.get("id")
                check(
                    anchor and anchor not in ids and not re.search(r"[\s#]", anchor),
                    f"重复或无效 id {anchor}",
                )
                ids[anchor] = f"body{len(chunks)}.xhtml"
            if "src" in el.attrib or el.tag == "img":
                src = el.get("src", "")
                check(el.tag == "img" and "alt" in el.attrib, f"{name} 检查图像及 alt")
                if src not in assets:
                    assets[src] = image(args.work, src, args.photo_side)
            if "href" in el.attrib:
                url = el.get("href")
                check(
                    el.tag == "a" and url.startswith(("#", "https://", "http://", "mailto:")),
                    f"链接无效 {url}",
                )
                if url.startswith("#"):
                    links.append(url[1:])
    missing = set(links) - set(ids)
    check(not missing, f"链接目标不存在 {sorted(missing)[:20]}")
    check(any(text(root) for root in docs.values()), "正文为空，请核对 OCR 或文字层")
    if not headings:
        headings = [(1, next(iter(docs)), meta["title"])]
    nav = E.Element("nav", id="book-toc")
    check("book-toc" not in ids, "请保留 book-toc 给目录")
    E.SubElement(nav, "h1").text = "目录" if meta["lang"].startswith("zh") else "Contents"
    top = E.SubElement(nav, "ol")
    stack = []
    for depth, anchor, label in headings:
        while stack and stack[-1][0] >= depth:
            stack.pop()
        container = top
        if stack:
            parent = stack[-1][1]
            container = parent.find("ol")
            if container is None:
                container = E.SubElement(parent, "ol")
        item = E.SubElement(container, "li")
        E.SubElement(item, "a", href="#" + anchor).text = label
        stack.append((depth, item))

    def routed(el):
        clone = deepcopy(el)
        for a in clone.iter("a"):
            url = a.get("href", "")
            if url.startswith("#"):
                a.set("href", ids[url[1:]] + url)
        return serialize(clone)

    files = {"reader.css": CSS.encode(), "cover.jpg": cover(meta, args), **assets}
    front = '<img src="cover.jpg" alt="' + escape(meta["title"]) + '"/>'
    files["cover.xhtml"] = page(meta, front, "cover")
    files["nav.xhtml"] = page(meta, routed(nav).replace("<nav ", '<nav epub:type="toc" ', 1))
    for i, chunk in enumerate(chunks, 1):
        files[f"body{i}.xhtml"] = page(meta, "".join(map(routed, chunk)))
    printable = (
        '<div class="cover">'
        + front
        + "</div>"
        + E.tostring(nav, method="html", encoding="unicode")
        + "<main>"
        + "".join(E.tostring(d, method="html", encoding="unicode") for d in docs.values())
        + "</main>"
    )
    return (
        files,
        printable,
        {
            "headings": len(headings),
            "internal_links": len(links),
            "images": len(assets),
            "characters": sum(len(text(d)) for d in docs.values()),
        },
    )


def epub(path, files, meta):
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = []
    spine = []
    for i, name in enumerate(files):
        prop = {"nav.xhtml": ' properties="nav"', "cover.jpg": ' properties="cover-image"'}.get(name, "")
        mime = MIME[name.split(".")[-1]]
        items.append(f'<item id="r{i}" href="{name}" media-type="{mime}"{prop}/>')
        if name.endswith(".xhtml"):
            spine.append(f'<itemref idref="r{i}"/>')
    author = f"<dc:creator>{escape(meta['author'])}</dc:creator>" if meta["author"] else ""
    package = f"""<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:uuid:{uuid.uuid4()}</dc:identifier>
    <dc:title>{escape(meta["title"])}</dc:title>{author}<dc:language>{escape(meta["lang"])}</dc:language>
    <meta property="dcterms:modified">{stamp}</meta></metadata>
    <manifest>{"".join(items)}</manifest><spine>{"".join(spine)}</spine></package>"""
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OPS/package.opf", package)
        for n, data in files.items():
            z.writestr("OPS/" + n, data)
    with zipfile.ZipFile(path) as z:
        check(
            z.testzip() is None and all(z.read("OPS/" + n) == data for n, data in files.items()),
            "EPUB 回读不一致",
        )
    from importlib.util import find_spec

    jar = Path(find_spec("epubcheck").origin).with_name("epubcheck.jar")
    result = subprocess.run(
        ["java", "-jar", str(jar), str(path), "--failonwarnings"],
        check=False,
        capture_output=True,
        text=True,
    )
    check(result.returncode == 0, (result.stdout + result.stderr)[:3000])
    return "passed"


def render_pdf(tab, tmp, path, meta, printable):
    import pymupdf as fitz

    css = CSS + (HERE / "print.css").read_text(encoding="utf8")
    source = tmp / "print.html"
    source.write_text(
        f'<!doctype html><html lang="{escape(meta["lang"])}"><meta charset="utf-8"><title>{escape(meta["title"])}</title><style>{css}</style><body>{printable}</body></html>',
        encoding="utf8",
    )
    tab.goto(source.as_uri())
    tab.evaluate("() => document.fonts.ready")
    check(
        tab.evaluate("Array.from(document.images).every(i=>i.complete&&i.naturalWidth)"), "PDF 存在缺图"
    )
    binary = tab.pdf(prefer_css_page_size=True, print_background=True, tagged=True, outline=True)
    with fitz.open(stream=binary, filetype="pdf") as doc:
        doc.set_metadata({**doc.metadata, "title": meta["title"], "author": meta["author"]})
        doc.save(path, garbage=3, deflate=True)
    with fitz.open(path) as doc:
        empty = []
        pages = []
        for p in doc:
            pages.append(p.get_text())
            pix = p.get_pixmap(matrix=fitz.Matrix(0.5, 0.5))
            if min(pix.samples) > 245:
                empty.append(p.number + 1)
        extracted = re.sub(r"\s+", "", "".join(pages[2:]))
        body = re.sub(r"\s+", "", tab.locator("main").inner_text())
        check(extracted and len(extracted) >= 0.9 * len(body), "PDF 正文文字层不完整，请检查字体和分页")
        check(not empty, f"PDF 空白页 {empty[:15]}")
        return {
            "pages": len(doc),
            "bookmarks": len(doc.get_toc()),
            "links": sum(len(p.get_links()) for p in doc),
        }


def viewport(tab, tmp, files):
    results = []
    for width, size, dark in [(320, 16, False), (390, 24, True), (844, 19, False)]:
        tab.set_viewport_size({"width": width, "height": 740 if width < 800 else 390})
        for name in files:
            if not name.endswith(".xhtml"):
                continue
            tab.goto((tmp / name).as_uri())
            tab.add_style_tag(
                content=f"html{{font-size:{size}px;"
                + ("background:#151515;color:#eee" if dark else "")
                + "}"
            )
            err = tab.evaluate("""() => {
              const missing=[...document.images].filter(i=>!i.complete || !i.naturalWidth);
              return [document.documentElement.scrollWidth-innerWidth,missing.length,
              [...document.querySelectorAll('img')].filter(x=>x.getBoundingClientRect().width<1).length]
            }""")
            if err[0] > 2 or err[1] or err[2]:
                results.append((name, width, err))
    check(not results, f"窄屏溢出或图片异常 (文件,宽度,[溢出,未加载,零宽]) {results[:10]}")
    return [320, 390, 844]


def publish(args):
    from playwright.sync_api import sync_playwright

    meta, docs = audit(args.work)
    original(meta)
    pending = [k for k, v in meta["units"].items() if not v["review"].strip()]
    if args.final:
        check(not pending, f"尚未复核 {pending[:8]}")
        check(
            not meta["selected"] or len({int(re.search(r"\d+", k)[0]) for k in docs}) == meta["total"],
            "抽样稿不能作为全书交付",
        )
    files, printable, report = contents(meta, docs, args)
    report.update(pending=len(pending), selected=meta["selected"], final=args.final)
    title = slug(meta["title"])
    out = args.output.resolve()
    check(not out.exists(), "请为此次构建指定新目录")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder, tempfile.TemporaryDirectory() as tmp:
        dest = Path(folder)
        tmp = Path(tmp)
        for n, data in files.items():
            f = tmp / n
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(data)
        (dest / (title + "-封面.jpg")).write_bytes(files["cover.jpg"])
        if args.format != "pdf":
            report["epubcheck"] = epub(dest / (title + ".epub"), files, meta)
        with sync_playwright() as p:
            chrome = p.chromium.launch(
                channel=None if Path(p.chromium.executable_path).exists() else "chrome"
            )
            tab = chrome.new_page()
            tab.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith("file:") else route.abort()
                ),
            )
            if args.format != "pdf":
                report["widths"] = viewport(tab, tmp, files)
            if args.format != "epub":
                report["pdf"] = render_pdf(tab, tmp, dest / (title + ".pdf"), meta, printable)
            chrome.close()
        original(meta)
        report["bytes"] = {f.name: f.stat().st_size for f in dest.iterdir()}
        report["over_budget"] = [n for n, size in report["bytes"].items() if size > args.budget_mb * 1e6]
        if args.final:
            check(not report["over_budget"], "文件超出目标体积，请调节图片或分册")
        save(args.work / "build.json", report)
        print(report)
        dest.rename(out)

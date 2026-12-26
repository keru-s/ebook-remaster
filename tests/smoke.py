"""Build a short original book, verify outputs, and exercise failure paths."""

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pymupdf
from lxml import etree as E
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def run(*args, failure=None):
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/book.py", *args], check=False, capture_output=True, text=True
    )
    if failure:
        assert result.returncode and failure in result.stderr, result.stderr
    else:
        assert not result.returncode, result.stderr
        print(result.stdout.strip())


def check_broken_books(folder, book):
    sys.path.insert(0, str(ROOT / "scripts"))
    from validation import validate_epub

    with zipfile.ZipFile(book) as z:
        original = {name: z.read(name) for name in z.namelist()}
    for name, old, new, error in [
        ("mimetype", "application/epub+zip", "text/plain", "mimetype"),
        ("OPS/assets/tide.svg", None, None, "清单资源不存在"),
        ("OPS/body1.xhtml", 'src="assets/tide.svg"', 'src="assets/missing.svg"', "图片引用无效"),
        ("OPS/body1.xhtml", 'id="n"', 'id="ref"', "重复或空白锚点"),
        ("OPS/body1.xhtml", '#n"', '#lost"', "书内引用失效"),
        ("OPS/nav.xhtml", 'epub:type="toc"', 'epub:type="other"', "toc 导航"),
        ("OPS/package.opf", 'idref="', 'idref="missing-', "阅读顺序"),
        ("OPS/package.opf", 'properties="cover-image"', "", "封面标记"),
    ]:
        bad = folder / "invalid.epub"
        with zipfile.ZipFile(bad, "w") as z:
            for entry, data in original.items():
                if entry == name:
                    if old is None:
                        continue
                    assert old.encode() in data, old
                    data = data.replace(old.encode(), new.encode(), 1)
                z.writestr(entry, data)
        try:
            validate_epub(bad)
        except ValueError as exc:
            assert error in str(exc), exc
        else:
            raise AssertionError(f"漏报 {error}")
        bad.unlink()


def exercise(folder):
    src = folder / "source.txt"
    work = folder / "edit"
    out = folder / "delivery"
    old = "第一章 潮聲\n我們在退潮前抵達海邊。\n第二章 回程\n潮水已經漫過礁石。"
    src.write_text(old, encoding="utf8")
    run("ingest", src, work, "--title", "潮汐手记", "--author", "海岸观察组")
    run("ingest", src, work, "--title", "潮汐手记", failure="新的工作目录")
    run("build", work, out, "--final", failure="尚未复核")
    svg = folder / "tide.svg"
    svg.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="245" viewBox="0 0 600 245">
    <path d="M24 130 Q160 10 300 130 T576 130" stroke="#19616a" stroke-width="7" fill="none"/>
    <circle cx="162" cy="70" r="8" fill="#b05236"/>
    <text x="162" y="47" text-anchor="middle" font-size="32" fill="#163c42">涨潮</text>
    <text x="440" y="234" text-anchor="middle" font-size="32" fill="#163c42">退潮</text>
    </svg>""",
        encoding="utf8",
    )
    run("art", svg, work / "assets/tide.svg", "--mode", "outline")
    pic = folder / "ink.png"
    im = Image.new("RGB", (420, 180), "white")
    ImageDraw.Draw(im).ellipse((120, 20, 280, 150), outline="black", width=4)
    im.save(pic)
    run("art", pic, folder / "ring.svg", "--mode", "trace", "--crop", "90", "10", "310", "165")
    assert b"<path" in (folder / "ring.svg").read_bytes()
    draft = work / "draft/p00001.xhtml"
    raw = draft.read_text(encoding="utf8")
    assert "我们在退潮前抵达海边" in raw
    added = raw.replace(
        "</p>",
        '<a id="ref" href="#n">[1]</a></p><figure><img src="assets/tide.svg" alt="潮位变化"/><figcaption>图一　潮位示意</figcaption></figure>',
        1,
    )
    draft.write_text(added, encoding="utf8")
    run("build", work, out, failure="链接目标不存在")
    assert not out.exists()
    draft.write_text(
        added.replace(
            "</section>", '<aside id="n">这里只记录了观察顺序。<a href="#ref">返回</a></aside></section>'
        ),
        encoding="utf8",
    )
    meta = json.loads((work / "book.json").read_text(encoding="utf8"))
    meta["units"]["p00001"]["review"] = "核对原稿两段正文，新增示意图与往返注释"
    (work / "book.json").write_text(json.dumps(meta), encoding="utf8")
    run("build", work, out, "--final")
    report = json.loads((work / "build.json").read_text(encoding="utf8"))
    assert report["python_epub"]["status"] == "passed" and report["python_epub"]["toc"] == 2
    assert report["epubcheck"] == "not_requested"
    check_broken_books(folder, out / "潮汐手记.epub")
    assert src.read_text(encoding="utf8") == old
    assert sorted(p.suffix for p in out.iterdir()) == [".epub", ".jpg", ".pdf"]
    with zipfile.ZipFile(out / "潮汐手记.epub") as z:
        assert z.read("OPS/cover.jpg") == (out / "潮汐手记-封面.jpg").read_bytes()
        paths = E.fromstring(z.read("OPS/assets/tide.svg"))
        assert len(paths.findall(".//{*}path")) >= 5
        assert not paths.findall(".//{*}text")
        assert len(E.fromstring(z.read("OPS/nav.xhtml")).findall(".//{*}a")) == 2
    with pymupdf.open(out / "潮汐手记.pdf") as doc:
        assert doc.metadata["title"] == "潮汐手记"
        assert "我们在退潮前" in "".join(p.get_text() for p in doc)
        assert doc.get_toc()[0][1] == "目录" and len(doc.get_toc()) >= 3
        doc[-1].get_pixmap(matrix=pymupdf.Matrix(2, 2)).save(folder / "scan.png")
    scan = folder / "scan"
    run("ingest", folder / "scan.png", scan, "--title", "潮汐手记", "--cross")
    assert (scan / "raw/p00001.alt.json").exists()
    rows = json.loads((scan / "raw/p00001.json").read_text(encoding="utf8"))
    assert len(rows) >= 2 and all(len(row["box"]) == 4 for row in rows)
    run("proof", scan, "--against", work)
    assert (scan / "comparison.diff").is_file()
    again = folder / "again"
    run("ingest", out / "潮汐手记.epub", again, "--title", "潮汐手记")
    run("proof", again, "--against", work)
    assert (again / "comparison.diff").read_text(encoding="utf8") == ""
    assert not E.parse(again / "draft/p00001.xhtml").findall(".//img")
    assert E.parse(again / "raw/p00001.xhtml").findall(".//img")
    run("build", again, folder / "roundtrip", "--format", "epub", "--cover", out / "潮汐手记-封面.jpg")
    with zipfile.ZipFile(folder / "roundtrip/潮汐手记.epub") as z:
        assert len(E.fromstring(z.read("OPS/nav.xhtml")).findall(".//{*}a")) == 2
    run(
        "ingest",
        out / "潮汐手记.pdf",
        folder / "pdf",
        "--pages",
        "3",
        "--title",
        "潮汐手记",
        "--ocr",
        "never",
    )
    assert "退潮" in (folder / "pdf/draft/p00003.xhtml").read_text(encoding="utf8")
    src.write_text(old + "。", encoding="utf8")
    try:
        run("build", work, folder / "changed", failure="原件已改变")
    finally:
        src.write_text(old, encoding="utf8")
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        path.mkdir()
        exercise(path)
    else:
        with tempfile.TemporaryDirectory() as directory:
            exercise(Path(directory))

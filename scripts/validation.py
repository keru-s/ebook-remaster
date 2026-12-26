"""Validate this builder's EPUB 3 output. Full EPUBCheck is a separate opt-in."""

import posixpath
import shutil
import subprocess
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_STORED, ZipFile

from common import check, text, xml

OCF = "{urn:oasis:names:tc:opendocument:xmlns:container}"
OPF = "{http://www.idpf.org/2007/opf}"
DC = "{http://purl.org/dc/elements/1.1/}"
HTML = "{http://www.w3.org/1999/xhtml}"
TYPE = "{http://www.idpf.org/2007/ops}type"
MIME = {
    "svg": "image/svg+xml",
    "jpg": "image/jpeg",
    "png": "image/png",
    "xhtml": "application/xhtml+xml",
    "css": "text/css",
}


def resolve(base, url):
    ref = urlsplit(url)
    path = unquote(ref.path)
    check(not ref.scheme and not ref.netloc and not path.startswith("/"), f"非书内资源 {url}")
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), path)) if path else base
    return name, unquote(ref.fragment)


def validate_epub(path):
    """Check the serialized archive, independently of the in-memory manuscript."""
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = set(archive.namelist())
        check(len(names) == len(entries) and archive.testzip() is None, "EPUB 存在重复或损坏的文件")
        check(
            entries
            and entries[0].filename == "mimetype"
            and entries[0].compress_type == ZIP_STORED
            and not entries[0].extra
            and archive.read("mimetype") == b"application/epub+zip",
            "mimetype 应为首个文件，内容正确且无压缩或扩展字段",
        )
        container = "META-INF/container.xml"
        check(container in names, "EPUB 缺少 container.xml")
        roots = xml(archive.read(container)).findall(f"{OCF}rootfiles/{OCF}rootfile")
        check(len(roots) == 1 and roots[0].get("full-path") in names, "EPUB 缺少有效的包文档")
        opf_path = roots[0].get("full-path")
        package = xml(archive.read(opf_path))
        check(package.tag == OPF + "package" and package.get("version") == "3.0", "包文档版本错误")
        for key in ("title", "language", "identifier"):
            node = package.find(f"{OPF}metadata/{DC}{key}")
            check(node is not None and text(node), f"缺少元数据 {key}")
            if key == "identifier":
                check(
                    node.get("id") and node.get("id") == package.get("unique-identifier"),
                    "书籍标识符错误",
                )
        manifest = {}
        props = {"nav": [], "cover-image": []}
        for item in package.findall(f"{OPF}manifest/{OPF}item"):
            id_ = item.get("id")
            name, fragment = resolve(opf_path, item.get("href", ""))
            check(id_ and id_ not in manifest and not fragment, f"无效清单项 {id_}")
            check(name in names, f"清单资源不存在 {name}")
            mime = MIME.get(name.rsplit(".", 1)[-1])
            check(mime and mime == item.get("media-type"), f"资源类型不符 {name}")
            manifest[id_] = name
            for prop, matches in props.items():
                if prop in item.get("properties", "").split():
                    matches.append(name)
        resources = set(manifest.values())
        check(
            len(resources) == len(manifest) and resources == names - {"mimetype", container, opf_path},
            "资源清单与归档内容不一致",
        )
        check(
            props["cover-image"] == [posixpath.join(posixpath.dirname(opf_path), "cover.jpg")],
            "缺少唯一的 JPEG 封面标记",
        )
        spine = [manifest.get(r.get("idref")) for r in package.findall(f"{OPF}spine/{OPF}itemref")]
        chapters = {n for n in resources if n.endswith(".xhtml")}
        check(
            len(spine) >= 3 and len(spine) == len(chapters) and set(spine) == chapters,
            "阅读顺序有缺失或重复",
        )
        check(len(props["nav"]) == 1 and props["nav"][0] in chapters, "目录清单项无效")
        ids = {}
        refs = []
        toc = []
        for name in chapters:
            doc = xml(archive.read(name))
            body = doc.find(HTML + "body")
            check(doc.tag == HTML + "html" and body is not None, f"XHTML 缺少正文 {name}")
            anchors = doc.xpath("//@id")
            ids[name] = set(anchors)
            check(len(anchors) == len(ids[name]) and "" not in ids[name], f"重复或空白锚点 {name}")
            if name == props["nav"][0]:
                menus = [nav for nav in body.iter(HTML + "nav") if "toc" in nav.get(TYPE, "").split()]
                check(len(menus) == 1, "缺少唯一的 toc 导航")
                toc = menus[0].findall(f"{HTML}ol//{HTML}a")
                check(
                    toc
                    and all(
                        text(a) and resolve(name, a.get("href", ""))[0] in chapters - {name} for a in toc
                    ),
                    "目录为空或目录项无效",
                )
            for img in body.iter(HTML + "img"):
                src = img.get("src", "")
                target, _ = resolve(name, src)
                check(
                    src and target in resources and target.endswith((".jpg", ".png", ".svg")),
                    f"图片引用无效 {name} → {src}",
                )
            for el in doc.iter():
                for attr in ("href", "src"):
                    if attr not in el.attrib:
                        continue
                    url = el.get(attr)
                    if el.tag == HTML + "a" and url.startswith(("http://", "https://", "mailto:")):
                        continue
                    check(url, f"空引用 {name}")
                    refs.append((name, url))
        for base, url in refs:
            name, anchor = resolve(base, url)
            check(
                name in resources and (not anchor or anchor in ids.get(name, ())),
                f"书内引用失效 {base} → {url}",
            )
    return {
        "status": "passed",
        "resources": len(resources),
        "spine": len(spine),
        "toc": len(toc),
        "references": len(refs),
    }


def run_epubcheck(path):
    java = shutil.which("java")
    check(java, "已要求 EPUBCheck，但未找到 Java。请配置 Java，或去掉 --epubcheck 使用 Python 检查。")
    spec = find_spec("epubcheck")
    check(
        spec is not None and spec.origin,
        "请用 uv run --locked --extra epubcheck scripts/book.py build … --epubcheck",
    )
    jar = Path(spec.origin).with_name("epubcheck.jar")
    result = subprocess.run(
        [java, "-jar", str(jar), str(path), "--failonwarnings"],
        check=False,
        capture_output=True,
        text=True,
    )
    check(
        result.returncode == 0,
        "EPUBCheck 未通过，检查 Java 环境及以下输出\n" + (result.stdout + result.stderr)[:3000],
    )
    return "passed"

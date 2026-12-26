"""Shared manuscript format and safety checks."""

import hashlib
import json
import re
from pathlib import Path

from lxml import etree as E


def check(condition, message):
    if not condition:
        raise ValueError(message)


def inside(root, name):
    path = (root / name).resolve()
    check(path.is_relative_to(root.resolve()), f"路径越界 {name}")
    return path


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def xml(data):
    result = E.fromstring(data, E.XMLParser(resolve_entities=False, no_network=True))
    check(
        not result.getroottree().docinfo.internalDTD
        or not result.getroottree().docinfo.internalDTD.entities(),
        "禁止 XML 实体",
    )
    return result


def text(el):
    return "".join(el.itertext()).strip()


def slug(value):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value).strip(" .") or "book"


def part(work, key):
    check(re.fullmatch(r"p\d+[a-z]?", key), f"未知稿件编号 {key}")
    return Path(work) / "draft" / (key + ".xhtml")


def clean(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value)


TAGS = {
    "section",
    "article",
    "header",
    "footer",
    "main",
    "div",
    "blockquote",
    "aside",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "hr",
    "br",
    "span",
    "em",
    "i",
    "b",
    "strong",
    "u",
    "s",
    "sup",
    "sub",
    "small",
    "code",
    "pre",
    "samp",
    "kbd",
    "mark",
    "q",
    "cite",
    "abbr",
    "time",
    "ol",
    "ul",
    "li",
    "dl",
    "dt",
    "dd",
    "table",
    "caption",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "figure",
    "figcaption",
    "img",
    "a",
    "ruby",
    "rt",
    "rp",
    "bdi",
    "bdo",
    "wbr",
}
ATTRS = {
    "id",
    "class",
    "lang",
    "title",
    "alt",
    "src",
    "href",
    "colspan",
    "rowspan",
    "scope",
    "start",
    "value",
    "dir",
}

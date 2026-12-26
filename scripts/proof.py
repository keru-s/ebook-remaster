"""Evidence for the human or agent proofreader. No automatic acceptance."""

import re
from difflib import unified_diff

from common import check, part, read, save, text, xml
from sources import CC, fingerprint


def manuscript(work, meta):
    check(
        read(work / "raw" / "order.json") == list(meta["units"]),
        "校订单元缺失或顺序改变，请按来源清单核查",
    )
    files = {p.stem for p in (work / "draft").glob("*.xhtml")}
    check(files == set(meta["units"]), "校订稿与 book.json 单元不一致")
    return {k: xml(part(work, k).read_bytes()) for k in meta["units"]}


def sentences(s):
    return re.split(r"(?<=[。！？；])", re.sub(r"\s+", "", s))


def diff(a, b):
    return list(unified_diff(sentences(a), sentences(b), n=1, lineterm=""))


def audit(work, against=None):
    meta = read(work / "book.json")
    docs = manuscript(work, meta)
    report = {}
    for k, doc in docs.items():
        entry = meta["units"][k]
        draft = text(doc)
        base = work / "raw"
        raw = text(xml((base / (k + ".xhtml")).read_bytes()))
        flags = list(entry["issues"])
        for l, r in ("“”", "「」", "（）", "《》", "『』", "【】"):
            if draft.count(l) != draft.count(r):
                flags.append("核对跨页或缺失 " + l + r)
        for m in re.finditer(r".{0,12}(?:[�□]|[\ue000-\uf8ff]|[0-9]{5,}|[，。]{2,}).{0,12}", draft):
            flags.append(m[0])
        imgs = doc.findall(".//img")
        if len(imgs) != entry["figures"]:
            flags.append(f"图数 {entry['figures']} → {len(imgs)}")
        if any(not im.get("alt") for im in imgs):
            flags.append("核对空白图像说明")
        alt = base / (k + ".alt.json")
        report[k] = {
            "source": entry["source"],
            "review": entry["review"],
            "issues": flags,
            "changes": diff(CC.convert(raw) if not meta.get("keep_script") else raw, draft),
            "ocr_diff": diff(raw, "".join(r["text"] for r in read(alt))) if alt.exists() else [],
        }
    save(work / "proof.json", report)
    if against:
        other = manuscript(against, read(against / "book.json"))

        def body(data):
            return CC.convert("".join(map(text, data.values())))

        delta = diff(body(other), body(docs))
        (work / "comparison.diff").write_text("\n".join(delta), encoding="utf8")
    print(
        f"{len(report)} 单元，{sum(not x['review'].strip() for x in report.values())} 待核对，详见 {work / 'proof.json'}"
    )
    return meta, docs


def original(meta):
    from pathlib import Path

    check(fingerprint(Path(meta["source"])) == meta["sha256"], "原件已改变")

"""Package only the reviewed distribution files. Never walk a library or a venv."""

from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ".gitignore",
    "SKILL.md",
    "README.md",
    "agents/openai.yaml",
    "docs/preview.jpg",
    "pyproject.toml",
    "uv.lock",
    "references/scans.md",
    "references/editing.md",
    "references/art.md",
    "scripts/book.py",
    "scripts/common.py",
    "scripts/sources.py",
    "scripts/art.py",
    "scripts/proof.py",
    "scripts/publish.py",
    "scripts/validation.py",
    "scripts/reader.css",
    "scripts/print.css",
    "scripts/package_skill.py",
    "tests/smoke.py",
)


def package(target):
    content = {}
    for name in FILES:
        file = ROOT / name
        if file.resolve(strict=True) != file:
            raise ValueError(f"拒绝打包符号链接 {file}")
        content["ebook-remaster/" + name] = file.read_bytes()
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for key, value in content.items():
            archive.writestr(key, value)
    with ZipFile(target) as archive:
        if archive.testzip() or {key: archive.read(key) for key in archive.namelist()} != content:
            raise ValueError("ZIP 回读失败")
    print(f"{target}: {len(content)} files, {target.stat().st_size} bytes")


if __name__ == "__main__":
    parser = ArgumentParser(description="生成可独立安装的 ebook-remaster ZIP")
    parser.add_argument("target", type=Path)
    package(parser.parse_args().target)

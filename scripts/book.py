"""Local edition workflow. Run with uv run --project <skill> <skill>/scripts/book.py."""

from argparse import ArgumentParser
from pathlib import Path

from common import check


def main():
    cli = ArgumentParser(description="电子书高清重排")
    actions = cli.add_subparsers(dest="cmd", required=True)

    def command(name, help):
        return actions.add_parser(name, help=help, description=help)

    src = command("ingest", "提取到全新工作目录。扫描页自动 OCR，默认转简体")
    src.add_argument("source", type=Path)
    src.add_argument("work", type=Path)
    src.add_argument("--title", required=True)
    src.add_argument("--author", default="")
    src.add_argument("--lang", default="zh-CN")
    src.add_argument("--keep-script", action="store_true", help="保留源文字字形")
    src.add_argument("--pages", help="仅 PDF 或图集，物理页从 1 开始，如 1,5-8")
    src.add_argument("--ocr", choices=["auto", "always", "never"], default="auto")
    src.add_argument("--dpi", type=int, default=220)
    src.add_argument("--vertical", action="store_true", help="按从右到左的竖栏读取")
    src.add_argument(
        "--spread", choices=["single", "rtl", "ltr"], default="single", help="双页扫描先右或先左"
    )
    src.add_argument("--bands", type=float, nargs="+", help="竖排分段的纵向分界比例，如 0.4 0.75")
    src.add_argument("--cross", action="store_true", help="追加对比度增强后的 OCR 供复核")
    art = command("art", "裁图、清理线稿、矢量描摹或将简易 SVG 文字转路径")
    art.add_argument("source", type=Path)
    art.add_argument("output", type=Path)
    art.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    art.add_argument("--mode", choices=["crop", "clean", "trace", "outline"], default="crop")
    art.add_argument("--font", help="字体路径，TTC 可追加 #序号")
    proof = command("proof", "输出逐页疑点、修订差异及可选的另一底本文字比对")
    proof.add_argument("work", type=Path)
    proof.add_argument("--against", type=Path, help="另一本已提取的工作目录")
    build = command("build", "按校订稿输出到新目录，同时导出 JPEG 封面")
    build.add_argument("work", type=Path)
    build.add_argument("output", type=Path)
    build.add_argument("--format", choices=["both", "pdf", "epub"], default="both")
    build.add_argument(
        "--epubcheck",
        action="store_true",
        help="在 Python 检查之外运行 EPUBCheck，需安装可选依赖和 Java",
    )
    build.add_argument("--cover", type=Path, help="使用设计好的完整封面，比例 2:3")
    build.add_argument("--font", help="封面字体路径，TTC 可追加 #序号")
    build.add_argument("--photo-side", type=int, help="在成品内缩小 JPEG 长边，单位像素")
    build.add_argument("--budget-mb", type=float, default=95, help="单个文件体积预警线，十进制 MB")
    build.add_argument(
        "--final", action="store_true", help="要求全量输入、每单元已复核、体积合格并通过自动检查"
    )
    a = cli.parse_args()
    if a.cmd == "ingest":
        from sources import IMAGES, ingest

        if a.pages or a.vertical or a.spread != "single" or a.cross or a.ocr != "auto":
            check(
                a.source.is_dir() or a.source.suffix.lower() in IMAGES | {".pdf"},
                "此选项仅适用于 PDF 和图片",
            )
        check(a.dpi > 0 and a.title.strip(), "核对 DPI 与书名")
        check(
            not a.bands or (a.vertical and all(0 < x < 1 for x in a.bands)),
            "分段值须介于 0 和 1 并开启 --vertical",
        )
        ingest(a)
    elif a.cmd == "art":
        from art import process

        process(a)
    elif a.cmd == "proof":
        from proof import audit

        audit(a.work, a.against)
    else:
        from publish import publish

        if a.epubcheck and a.format == "pdf":
            cli.error("--epubcheck 仅适用于 epub 或 both")
        publish(a)


if __name__ == "__main__":
    main()

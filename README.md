# ebook-remaster · 电子书高清重排

把扫描 PDF、双页翻拍或旧电子书做成适合手机阅读的简体横排本。用同一份校订稿生成**可调字号的 EPUB、可搜索的 PDF 和独立 JPEG 封面**，也可以只选一种书籍格式。

[下载 Skill](https://github.com/keru-s/ebook-remaster/releases/latest/download/ebook-remaster.zip) · [安装到 Codex](#安装到-codex) · [试做一本书](#试做一本书) · [命令行用法](#命令行用法)

![原创样书《潮汐手记》的独立封面、EPUB 深色阅读效果和 PDF 内页](docs/preview.jpg)

这是一套带 Python 脚本的 Codex Skill。脚本在本机提取文字、识别扫描页、转换繁简、处理图稿、排版和检查文件。智能体或编辑对照原页判断阅读顺序、校正识别错误、恢复脚注和重绘复杂插图。每次修改校订稿后，都可以重新生成两种格式，无需重跑整本书的 OCR。

## 安装到 Codex

下载 [ebook-remaster.zip](https://github.com/keru-s/ebook-remaster/releases/latest/download/ebook-remaster.zip)，把解压出的 `ebook-remaster` 文件夹放到 `~/.agents/skills/`。只在某个项目里用时，放到该项目的 `.agents/skills/`。确认文件夹里直接包含 `SKILL.md`。

也可以用 Git 安装到个人技能目录。以下命令适用于 macOS 和 Linux。

```sh
mkdir -p "$HOME/.agents/skills"
git clone https://github.com/keru-s/ebook-remaster.git "$HOME/.agents/skills/ebook-remaster"
cd "$HOME/.agents/skills/ebook-remaster"
```

### 环境准备

准备 [uv](https://docs.astral.sh/uv/)、中文字体和 Java 17 或更高版本。Java 用于 EPUBCheck。Linux 可安装 Noto CJK 和 fontconfig。进入技能目录运行以下命令。

```sh
uv sync --locked
uv run --locked playwright install chromium
```

已有可用的 Google Chrome 可省略第二行。项目使用 Python 3.12，首次安装需要联网下载依赖。OCR 和排版脚本在本机运行。通过智能体校读时，请按所用客户端的数据设置选择可提供的材料。

## 试做一本书

在 Codex 新开会话，附上文件，然后描述原书的版面和想要的成品。

> $ebook-remaster 这本扫描书每张有两页，先读右页，繁体竖排。请转成简体横排 EPUB，保留原书名和脚注，重绘示意图，另给一张封面。先拿连续三页确认阅读顺序，再处理全书。

如果想先看看完整流程，在技能目录用下列命令生成上图中的原创样书。请使用尚不存在的目录。

```sh
uv run --locked tests/smoke.py ../tide-demo
```

运行成功后，打开 `../tide-demo/delivery/` 即可看到 EPUB、PDF 和封面。测试还会对样书的一页做 OCR，回读 EPUB 和 PDF，核对目录、矢量图中文字、脚注链接和封面。

## 原书怎么处理

| 手里的材料 | 建议做法 |
| --- | --- |
| 扫描 PDF、双页翻拍、按页编号的图片 | 先抽查连续页，确定左右页顺序、竖栏方向和上下分段。见[识别与分栏](references/scans.md) |
| 文字 PDF | 优先提取文字层，对照原页补回图片里的小标题、署名和漏字 |
| EPUB、MOBI、AZW3 | 按阅读顺序提取正文、锚点和插图，检查原书样式、注释及目录层级 |
| UTF-8 TXT | 按行分段，复核章名、段落与标点 |
| 同一本书的另一版 | 分别提取，再[比较差异](references/editing.md#多底本和缺文)，按原页核实缺文与异文 |

简单黑白线稿可以自动描摹。结构图、数学公式和模糊图注需要参照原件处理。图内标签可转成独立 SVG 路径，降低换阅读器后丢字的风险。详见[图稿与公式](references/art.md)。

## 命令行用法

在技能目录运行。把示例中的路径、书名和作者换成自己的。使用有权处理、可直接读取的文件，来源不明的文件建议在隔离环境中处理。

```sh
uv run --locked scripts/book.py ingest ../原稿.pdf ../work --title "潮汐手记" --author "海岸观察组" --cross
uv run --locked scripts/book.py proof ../work
uv run --locked scripts/book.py build ../work ../preview --format epub
```

1. **提取**　`ingest` 为每本书创建工作目录。原始记录保存在 `raw/`，可编辑正文在 `draft/`，图片在 `assets/`。扫描页中的插图需要另行定位和裁取。
2. **校订**　查看 `proof.json`，按[校订与排版](references/editing.md)核对原页和正文，在 `book.json` 各单元的 `review` 中记录核对结果。修改后可重复运行 `proof`。疑点报告需要结合原件判断。
3. **试排**　打开预览，检查章节、断句、图片、目录和脚注往返。每次构建使用新目录。用 `--cover ../封面.jpg` 指定一张 2:3 的完整封面，省略时生成排字封面。
4. **定稿**　完成全量提取和校订后，运行下列命令。格式可选 `epub`、`pdf` 或 `both`。每种选择都附带独立封面。

```sh
uv run --locked scripts/book.py build ../work ../ready --format both --final
```

`--final` 会检查来源完整性、校对记录、文件体积和对应格式的构建结果。自动检查无法判断每一处校订是否正确。各子命令的参数可用 `--help` 查看。

### 准备导入微信读书

优先试用 EPUB。脚本运行 EPUBCheck，检查内部链接、图片加载以及三档屏宽下的溢出情况。默认单文件体积目标为 95 MB，可用 `--budget-mb` 调整。需要压缩时，试用 `--photo-side 1400` 缩小成品里的 JPEG，再放大检查图中文字。原件保持不变。

体积目标是排版预算。实际能否导入，以微信读书客户端的导入结果为准。脚本不会登录账号或代为上传。

## 反馈与打包

提交 [Issue](https://github.com/keru-s/ebook-remaster/issues) 时，请附上系统环境、命令、报错和能复现问题的最小示例。请勿公开私人书稿或包含个人信息的校订记录。

```sh
uv run --locked scripts/package_skill.py ../ebook-remaster.zip
```

打包脚本按文件清单生成安装包。仓库中的预览来自[原创测试稿](tests/smoke.py)，安装包不包含用户书籍、OCR 缓存、模型、字体或虚拟环境。

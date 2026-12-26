# ebook-remaster · 电子书高清重排

把扫描 PDF、双页翻拍或旧电子书做成适合手机阅读的简体横排本。用同一份校订稿生成**可调字号的 EPUB、可搜索的 PDF 和独立 JPEG 封面**，也可以只选一种书籍格式。

## 用 npx 安装到 Codex

装有 [Node.js](https://nodejs.org/) 和 Git 的电脑上，运行这一条命令即可把这个 Skill 安装到 Codex 的个人技能目录。

```sh
npx skills add keru-s/ebook-remaster -g -a codex -y
```

只想装到当前项目，就在项目根目录执行下面这条命令。两种方式任选一种。

```sh
npx skills add keru-s/ebook-remaster -a codex -y
```

新开 Codex 会话，附上原稿，输入你的需求。

> $ebook-remaster 这本扫描书每张有两页，先读右页，繁体竖排。请转成简体横排 EPUB，保留原书名和脚注，重绘示意图，另给一张封面。先拿连续三页确认阅读顺序，再处理全书。

![原创样书《潮汐手记》的独立封面、EPUB 深色阅读效果和 PDF 内页](docs/preview.jpg)

[首次运行](#环境准备) · [试做样书](#试做一本书) · [命令行用法](#命令行用法) · [ZIP 安装](#备用安装方式)

### 环境准备

`npx skills add` 负责安装技能和脚本。**首次转书**需要 [uv](https://docs.astral.sh/uv/)、中文字体和 Google Chrome 或 Playwright Chromium。uv 会按锁文件准备 Python 3.12 和依赖。已有 Chrome 时可以直接开始转书，首次运行需要联网下载依赖。Linux 可使用 Noto CJK 和 fontconfig。

手动运行脚本时，先进入技能目录。以下示例适用于 macOS 和 Linux。

| 安装范围 | 确认已安装 | 进入技能目录 |
| --- | --- | --- |
| 全局 | `npx skills list -g -a codex` | `cd "$HOME/.agents/skills/ebook-remaster"` |
| 当前项目 | `npx skills list -a codex` | `cd .agents/skills/ebook-remaster` |

没有 Chrome 时，在技能目录安装 Chromium。

```sh
uv run --locked playwright install chromium
```

脚本在本机提取文字、识别扫描页、处理图稿、排版和检查文件。智能体或编辑对照原页判断阅读顺序、校正错字、恢复脚注和重绘复杂插图。通过智能体校读时，请按所用客户端的数据设置选择可提供的材料。

## 试做一本书

进入技能目录，用下列命令生成上图中的原创样书。请使用尚不存在的输出目录。

```sh
uv run --locked tests/smoke.py "$HOME/tide-demo"
```

打开 `~/tide-demo/delivery/` 即可看到 EPUB、PDF 和封面。测试还会对样书的一页做 OCR，回读 EPUB 和 PDF，并用损坏的样本验证错误能否被拦截。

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

在技能目录运行。把示例中的路径、书名和作者换成自己的，工作稿和成品放在技能目录之外。使用有权处理、可直接读取的文件，来源不明的文件建议在隔离环境中处理。

```sh
uv run --locked scripts/book.py ingest "$HOME/Books/原稿.pdf" "$HOME/Books/work" --title "潮汐手记" --author "海岸观察组" --cross
uv run --locked scripts/book.py proof "$HOME/Books/work"
uv run --locked scripts/book.py build "$HOME/Books/work" "$HOME/Books/preview" --format epub
```

1. **提取**　`ingest` 为每本书创建工作目录。原始记录保存在 `raw/`，可编辑正文在 `draft/`，图片在 `assets/`。扫描页中的插图需要另行定位和裁取。
2. **校订**　查看 `proof.json`，按[校订与排版](references/editing.md)核对原页和正文，在 `book.json` 各单元的 `review` 中记录核对结果。修改后可重复运行 `proof`。疑点报告需要结合原件判断。
3. **试排**　打开预览，检查章节、断句、图片、目录和脚注往返。每次构建使用新目录。用 `--cover "$HOME/Books/封面.jpg"` 指定一张 2:3 的完整封面，省略时生成排字封面。
4. **定稿**　完成全量提取和校订后，运行下列命令。格式可选 `epub`、`pdf` 或 `both`。每种选择都附带独立封面。

```sh
uv run --locked scripts/book.py build "$HOME/Books/work" "$HOME/Books/ready" --format both --final
```

`--final` 会检查来源完整性、校对记录、文件体积和对应格式的构建结果。自动检查无法判断每一处校订是否正确。各子命令的参数可用 `--help` 查看。

### 默认检查与微信读书导入

默认使用 Python 回读生成的 EPUB，检查 ZIP 结构、元数据、资源清单、阅读顺序、封面、目录和书内链接。浏览器再检查图片加载和三档屏宽下的溢出情况。工作目录的 `build.json` 会分别记录 `python_epub` 和 `epubcheck` 的结果。

准备导入微信读书时优先试用 EPUB。单文件体积目标默认为 95 MB，可用 `--budget-mb` 调整。需要压缩时，试用 `--photo-side 1400` 缩小成品里的 JPEG，再放大检查图中文字。原件保持不变。实际能否导入，以客户端的导入结果为准。脚本不会登录账号或代为上传。

### 可选的 EPUBCheck

日常转书无需安装 Java。默认的结构检查只针对本工具生成的文件。若出版或分发需要 [W3C EPUBCheck](https://www.w3.org/publishing/epubcheck/) 的标准校验，准备 Java 17 或更高版本，再运行下列命令。

```sh
uv run --locked --extra epubcheck scripts/book.py build "$HOME/Books/work" "$HOME/Books/checked" --format epub --final --epubcheck
```

`--extra epubcheck` 让 uv 安装可选依赖，`--epubcheck` 要求构建时实际运行检查。缺少依赖、出现错误或警告都会中止此次构建。没有请求这项检查时，报告中的 `epubcheck` 为 `not_requested`。

### 备用安装方式

无法使用 npx 时，下载 [ebook-remaster.zip](https://github.com/keru-s/ebook-remaster/releases/latest/download/ebook-remaster.zip)，将解压得到的 `ebook-remaster` 文件夹放到 `~/.agents/skills/` 或项目的 `.agents/skills/` 下。确认文件夹里直接包含 `SKILL.md`。按[环境准备](#环境准备)配置后新开 Codex 会话。

## 反馈与打包

提交 [Issue](https://github.com/keru-s/ebook-remaster/issues) 时，请附上系统环境、命令、报错和能复现问题的最小示例。请勿公开私人书稿或包含个人信息的校订记录。

```sh
uv run --locked scripts/package_skill.py "$HOME/ebook-remaster.zip"
```

打包脚本按文件清单生成安装包。仓库中的预览来自[原创测试稿](tests/smoke.py)，安装包不包含用户书籍、OCR 缓存、模型、字体或虚拟环境。

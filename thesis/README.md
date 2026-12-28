# 硕士论文云端阅读入口

《面向端侧异构多核平台的热感知高能效任务调度研究》 · 重庆邮电大学

[最新云端 PDF](https://github.com/YBEMR/paper/blob/thesis-pdf/main.pdf) · [下载 PDF](https://github.com/YBEMR/paper/raw/refs/heads/thesis-pdf/main.pdf) · [编译进度](https://github.com/YBEMR/paper/actions/workflows/thesis-pdf.yml) · [编译记录](https://github.com/YBEMR/paper/blob/thesis-pdf/build.json)

修改正文时使用 `main` 分支下的 [thesis/main.tex](main.tex) 及其引用的章节。提交到 `main` 后，[GitHub Actions](https://github.com/YBEMR/paper/actions/workflows/thesis-pdf.yml) 自动编译，成功后更新 `thesis-pdf` 分支的 `main.pdf` 和按页提取的文本。编译进行中或失败时，链接仍指向上次成功的版本。

| 材料 | 路径 |
| --- | --- |
| 原审阅稿，含批注，81 页 | [thesis/main.pdf](main.pdf) |
| 主文件与题名信息 | [thesis/main.tex](main.tex) · [thesis/metadata.tex](metadata.tex) |
| 原审阅稿与批注定位 | [thesis/reading/README.md](reading/README.md) · [thesis/reading/annotations.md](reading/annotations.md)（23 处标记，其中 20 处含文字） |
| 绘图与表格 | [thesis/统一绘图与图表制作规范.md](统一绘图与图表制作规范.md) |
| 正文写作 | [thesis/论文写作风格指南_修订整合版.md](论文写作风格指南_修订整合版.md) |
| 师兄的《草稿1.pdf》 | [仓库根目录 main.pdf](../main.pdf) · [research/main_reference_extract.txt](../research/main_reference_extract.txt) |

## 在新会话中阅读

> 请通过 GitHub 打开 YBEMR/paper 的 main 分支，先读 thesis/README.md 和所需指南。以 thesis/main.tex 引用的章节为准。查看新排版时，读取 thesis-pdf 分支的 build.json 和 main.pdf，先确认它们对应当前源码。查看批注时，读取 main 分支的 thesis/main.pdf 及 thesis/reading/annotations.md。main 分支根目录的 main.pdf 是师兄的《草稿1》，仅供参考风格和排版。

- [云端编译记录](https://github.com/YBEMR/paper/blob/thesis-pdf/build.json) 中的 `source_commit` 对应编译所用提交，`thesis_tree` 是当时的论文目录哈希。若源码已更新，请先查本次编译状态。无法直接读 PDF 时，可在 [thesis-pdf 分支](https://github.com/YBEMR/paper/tree/thesis-pdf) 查看 `p001-010.txt` 等按 PDF 页序划分的正文。

- 阅读顺序以 [main.tex](main.tex) 中启用的章节为准。旧的 `research/latex/` 仅用于历史对照。涉及论文题名时，以当前 [metadata.tex](metadata.tex) 为准。
- 第二章见 [02-foundations.tex](chapters/02-foundations.tex)。第三章的 QLDP 见 [03-mixedprefix.tex](chapters/03-mixedprefix.tex)，其中还引用[任务与场景模型](chapters/03-02-01-task-scenes.tex)和[实验部分](chapters/03-06-experiments.tex)。文件名和交叉引用标签保持不变。第四章的 F-QLDP 已[登记](../FORMAL_ALGORITHMS.md)，[章节文件](chapters/04-search.tex)尚未在主文件中启用。
- 批注中的疑问供讨论使用。页码、公式和排版以 PDF 为准，符号和推导请结合 TeX 阅读。提取文本不包含图形，数学符号可能失真。
- 师兄的原稿在本仓库以 `main.pdf` 保存。已核对其 Git 文件哈希为 `c42b3444216558971c465e4b6c5d747e81031916`，与本地《草稿1.pdf》相同。[固定版本](https://github.com/YBEMR/paper/blob/4b5100568de3d685ced1a3e968bb2144ed8facd3/main.pdf)可用于复核。

## 编译与批注保护

云端使用 XeLaTeX、Fandol 和 TeX Gyre Termes，仅在临时副本中切换字体。云端 PDF 供阅读和修改核对。原批注仍对应审阅稿的页码。定稿时请用学校要求的字体检查分页、公式和图表。

需要重编时，可在 [Thesis PDF](https://github.com/YBEMR/paper/actions/workflows/thesis-pdf.yml) 页面选择 Run workflow 和 `main` 分支。所有更新均以 GitHub 上已提交的文件为准。本机尚未同步的改动不会进入云端编译。

在包含 [assets](assets/)、[chapters](chapters/) 和 [latex_settings](latex_settings/) 的 `thesis/` 副本中编译。使用 XeLaTeX、ctex 和论文指定字体（包括 Times New Roman）。在 Windows 上可执行以下 PowerShell 命令，将新 PDF 写到独立目录。

```powershell
New-Item -ItemType Directory -Force -Path build,build/chapters | Out-Null
foreach ($round in 1..3) {
    xelatex -no-shell-escape -output-directory=build -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw "XeLaTeX 编译失败" }
}
```

重编产生的 `build/main.pdf` 只包含 LaTeX 排版内容。直接覆盖现有 `main.pdf` 会丢失在 PDF 软件中添加的批注。更新时请保留带批注的源文件，按实际版本重新生成阅读文本和批注索引。

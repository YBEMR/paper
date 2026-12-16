# 硕士论文云端阅读入口

《面向端侧异构多核平台的热感知高能效任务调度研究》 · 重庆邮电大学

在 GitHub 连接器中打开 `YBEMR/paper` 的 `main` 分支，以本次读取时的提交为准。下列路径均从仓库根目录算起。本目录收录最近一次从本地同步的版本，本地后续修改需要再次同步。

| 材料 | 路径 |
| --- | --- |
| 本人论文，含原始批注，81 页 | [thesis/main.pdf](main.pdf) |
| 主文件与题名信息 | [thesis/main.tex](main.tex) · [thesis/metadata.tex](metadata.tex) |
| 按页阅读与定位 | [thesis/reading/README.md](reading/README.md) · [thesis/reading/annotations.md](reading/annotations.md)（23 处标记，其中 20 处含文字） |
| 绘图与表格 | [thesis/统一绘图与图表制作规范.md](统一绘图与图表制作规范.md) |
| 正文写作 | [thesis/论文写作风格指南_修订整合版.md](论文写作风格指南_修订整合版.md) |
| 师兄的《草稿1.pdf》 | [仓库根目录 main.pdf](../main.pdf) · [research/main_reference_extract.txt](../research/main_reference_extract.txt) |

## 在新会话中阅读

> 请通过 GitHub 打开 YBEMR/paper 的 main 分支，先读 thesis/README.md。以同一提交的 thesis/main.pdf 和 thesis/main.tex 实际引用的章节为准。按任务查阅两份指南。根目录 main.pdf 是师兄的《草稿1》，仅供参考写作结构和排版。若无法解析 PDF，请读 thesis/reading/、批注索引和对应 TeX，说明未核实的版面信息。

- 阅读顺序以 [main.tex](main.tex) 中启用的章节为准。旧的 `research/latex/` 仅用于历史对照。涉及论文题名时，以当前 [metadata.tex](metadata.tex) 为准。
- 第二章见 [02-foundations.tex](chapters/02-foundations.tex)。第三章见 [03-mixedprefix.tex](chapters/03-mixedprefix.tex)，其中还引用[任务与场景模型](chapters/03-02-01-task-scenes.tex)和[实验部分](chapters/03-06-experiments.tex)。节号从正文核对，文件名可能沿用旧编号。
- 批注中的疑问供讨论使用。页码、公式和排版以 PDF 为准，符号和推导请结合 TeX 阅读。提取文本不包含图形，数学符号可能失真。
- 师兄的原稿在本仓库以 `main.pdf` 保存。已核对其 Git 文件哈希为 `c42b3444216558971c465e4b6c5d747e81031916`，与本地《草稿1.pdf》相同。[固定版本](https://github.com/YBEMR/paper/blob/4b5100568de3d685ced1a3e968bb2144ed8facd3/main.pdf)可用于复核。

## 编译与批注保护

在包含 [assets](assets/)、[chapters](chapters/) 和 [latex_settings](latex_settings/) 的 `thesis/` 副本中编译。使用 XeLaTeX、ctex 和论文指定字体（包括 Times New Roman）。在 Windows 上可执行以下 PowerShell 命令，将新 PDF 写到独立目录。

```powershell
New-Item -ItemType Directory -Force -Path build,build/chapters | Out-Null
foreach ($round in 1..3) {
    xelatex -no-shell-escape -output-directory=build -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw "XeLaTeX 编译失败" }
}
```

重编产生的 `build/main.pdf` 只包含 LaTeX 排版内容。直接覆盖现有 `main.pdf` 会丢失手写入 PDF 的批注。更新时请保留带批注的源文件，按实际版本重新生成阅读文本和批注索引。

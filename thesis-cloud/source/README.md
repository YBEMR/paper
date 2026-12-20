# 面向端侧异构多核平台的热感知高能效任务调度研究

2026 年 12 月 20 日 · 第三章批注修订工程

## 2026-12-20 修订

根据用户对 86 页修订稿的 39 条批注，调整第三章 3.4.2–3.4.6 的论述顺序和文字；新增“基于一次枚举的代表性配额筛选示意图”，源文件位于 `assets/ch03/ch03_quota_single_enumeration.tex`。原有算法公式、实验节、数据、图表及其他章节保持不变。逐项修改记录见 [批注处理清单](revision/annotations_20261220.md)，相对 2026-12-17 正文变动见 [本次差异](revision/chapter3_annotations_20261220.diff)。

以下保留 2026-12-17 恢复工程的编译说明及版本依据。

## 编译方式

云端入口为 `main-cloud.tex`。在装有完整 TeX Live 和中文支持的云端编译平台中，选择 XeLaTeX 并将该文件设为主文件即可。带终端的云端工作区也可在工程根目录执行以下命令。

```bash
bash build-cloud.sh
```

脚本执行三轮 XeLaTeX，检查交叉引用、缺字、重复标签和内容溢出，再用 xdvipdfmx 生成 `main-cloud.pdf`。参考文献由正文直接引入，无需调用 BibTeX。编译时无需联网获取插图或访问个人电脑。

本次云端编译使用 TeX Live 2024、CTeX、xeCJK、Noto Serif CJK SC、Noto Sans CJK SC 与 Liberation Serif。缺少对应字体时，云端入口提供 Fandol 与 TeX Gyre Termes 作为备选。编译环境提供 TeX 发行版、宏包和字体。字体和版本差异可能改变分页。

## 版本与内容

- `main-cloud.tex` 与 `latex_settings/cloud-chinese.tex` 使用开放字体、标准数学字体和独立的算法排版命令。
- `main.tex` 与 `latex_settings/custom-chinese.tex` 为原模板入口，依赖原模板的字体和宏包。两套入口引用同一份正文。
- `chapters/03-mixedprefix.tex` 以用户重新上传的第三章原文件为基础。第 3.1 至 3.3 节保持原文。第 3.4 节根据上次的修订记录恢复分类配额、交织分配、跨场景搜索、节能量估计、动态规划、求解状态判断及复杂度分析。
- `chapters/03-06-experiments.tex` 包括第 3.5 和 3.6 节。保留原稿实验表格、插图和数学公式，依据此前的修改记录恢复部分分析文字。算法以 MixedPrefix 的 Exact 研究实现为准。
- 其他工程文件以 YBEMR/paper 的 4fec731 版本为基础。第 2.6.2 节按所附 79 页 PDF 第 33 页补回逐层筛选的论述。校徽、声明及 22 幅插图提取自用户上传的原稿，矢量图保留 PDF 内容流和字体资源，未附原始绘图项目。
- 与原稿相同，封面、摘要等仍有待填内容，第四章、第五章与附录尚未启用。本包是以原始文件为基础重新编译的修订工程，未对上次失效的压缩包做逐字节复原。

## 核对依据

`revision/chapter3.diff` 收录本版相对用户上传的两份第三章源码的改动，比较前已统一换行符和工程内文件名。`revision/figures.tsv` 记录每幅矢量图和声明在原 PDF 中的位置以及内容流校验值。

[第三章 Exact 补测归档](https://github.com/YBEMR/paper/tree/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217) 和 [精简算法对照归档](https://github.com/YBEMR/paper/tree/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_simplified_candidate_20261217) 提供相关的实验记录。本次恢复未重新运行求解器。

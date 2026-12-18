# 3.4.2（4）插图审阅稿

基于一次枚举的代表性配额筛选示意图（2026-12-18）。已实际编译并渲染检查，仅供审阅，尚未纳入正文，也未更新整篇论文 PDF 或源码压缩包。

- `ch03_quota_single_enumeration.tex`：TikZ 可编辑源文件，XeLaTeX 编译；中文使用 Noto Serif CJK SC（TTC index 2），英文使用 Liberation Serif，与云端论文的替代字体相匹配。
- `ch03_quota_single_enumeration.pdf`：矢量图。
- `ch03_quota_single_enumeration.png`：240 dpi 预览。

示意参数：三个负载上限，九个配额，R_E=R_L=2。配额仅用于阐释正文的筛选关系，不代表实际平台的实验数据或参数。按能耗分别保留 {B,C}、{E,B}、{G,E}，低负载代表 {A,B}，最终并集 {A,B,C,E,G}。逐档合并与独立筛选结果已核对一致。

编译：`xelatex -interaction=nonstopmode -halt-on-error ch03_quota_single_enumeration.tex`（需要 standalone、TikZ、xeCJK 和前述字体）。

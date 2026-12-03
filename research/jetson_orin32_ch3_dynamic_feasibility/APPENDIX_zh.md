# 动态可行域与机制诊断的数值附录

## 证据定义

三套冻结提交及输入哈希见 [登记](REGISTRATION.json)。绝对请求流、已认证的热史温度及 CPU/GPU/DLA 的在途状态由服务容量实验重建。完整能耗从优化时刻计至 16.30 秒。所有方案同时核验 300 ms 期限、97°C 局部热点、80°C 导热板和 40 W 实际模块峰值。以设备模拟的时间、功率和热模型为适用范围。

原目录由上一轮每个负载的确定性小菜单组成。解析目录使用冻结的整数区间与多配额原语，分别核对每个频档的容量平面和能耗平面。扩大目录还从预筛后的整数网格纳入稳态局部热、导热板、多个热节点分布、暖态 1 秒与 8 秒热投影和容量均衡代表。共同目录与宽目录的上限分别是 32 和 96，所有方法按同一顺序接收同一个目录。原菜单是共同目录、解析扩展目录和宽目录的子集。完整整数网格穷举用于第一窗边界及菜单核查，后续 16 窗的联合空间采用受限搜索。

普通方法按完整前缀能耗选保留路径。热方法还记录精确传播得到的峰值，前瞻方法计算同一工作点下一窗口候选的恒功率预测。所有终态共有能耗优先的完整认证顺序，首个通过独立复算的候选同时是本轮已评估终态中的最小安全能耗解。等评估量将每个动作分配给一个可用前缀，按窗口旋转。等墙钟允许同一动作从多个前缀出发。报告中的评估量计入每次实际触发时序与功率检查的父动作对。计时自前缀搜索开始，含终端认证与回执写入。共享目录的构造时间单独记录。各组一次运行，墙钟值随主机、进程调度和认证状态变化。

候选跟踪包含起始前缀 ID、动作、子前缀 ID、非法或保留状态、前缀能耗和风险值。最终窗的 `terminal` 表示进入共同认证队列。风险值与上界只用于搜索选择。旧菜单深度优先审计只有在所有分支用实际不可逆违反判定或逐一访问后，才记为指定目录不可行。非热容量预筛的窗口平均占用假设仍是目录边界之一，因此原生 40 W 的失败未扩展到任意物理可行调度。

## 数据与复现

在包含冻结输入和正式第三章函数对象的仓库根运行。使用 Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 与 Matplotlib 3.10.0。图件归档为带可编辑文字的 SVG 及 320 dpi PNG，绘图程序同时导出本地矢量 PDF。

```powershell
$study = 'research/jetson_orin32_ch3_dynamic_feasibility'
$scratch = Join-Path $env:TEMP 'orin32_dynamic_replay'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:NUMBA_NUM_THREADS = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:NUMBA_CACHE_DIR = Join-Path $env:TEMP 'orin32_dynamic_numba'
python -m pip install -r research/jetson_orin32_constrained_reference/requirements.txt numba==0.61.2
python "$study/catalog.py" register
python "$study/catalog.py" catalog
python "$study/campaign.py" hard --workers 3 --scratch $scratch
python "$study/campaign.py" mechanism --workers 6 --scratch $scratch
python "$study/campaign.py" probe --workers 4 --scratch $scratch
python "$study/campaign.py" posterior --workers 4 --scratch $scratch
python "$study/witnesses.py"
python "$study/summarize.py" --scratch $scratch
python "$study/plot_witness.py"
```

| 记录 | 内容 |
|---|---|
| [目录](results/catalog.json)、[目录审计](results/catalog_audit.csv.gz)、[代码绑定](results/construction.json) | 候选动作、节点平均功率、入选来源、解析覆盖、冻结函数摘要 |
| [困难流结果](results/hard_results.csv)、[各层搜索](results/hard_layers.csv.gz)、[首窗精确枚举](results/exact_first_window.csv) | 指定目录不可行、有界搜索未交付和已认证的安全见证，附首窗独立证书 |
| [困难流见证目录](results/witnesses/)、[同后缀配对](results/hard_paired_suffix.csv) | 全请求阶段、实际开关频率、各窗配额、六节点温度和功率事件、完整认证 |
| [机制统计](results/mechanism_summary.csv)、[逐条件机制结果](results/mechanism_results.csv)、[评估量对账](results/matched_eval_audit.csv) | 480 次运行、48 个固定条件，含终止原因、时间、峰值、能耗、期限和完整配额链 |
| [前缀保留日志](results/mechanism_layers.csv.gz)、[逐候选日志](results/trials/)、[机制配对](results/paired_mechanisms.csv)、[固定后缀诊断](results/mechanism_paired_suffix.csv) | 保留、剪枝、评估量配对以及更早前缀在后续菜单中的可扩展性 |
| [相邻负载](results/probe_results.csv)、[99°C 后验](results/posterior_results.csv)、[证书回执摘要](results/certified_receipts.csv)、[最终校验](results/validation.json) | 补充诊断、独立周期验证、有效回执 SHA-256 和交付总数 |

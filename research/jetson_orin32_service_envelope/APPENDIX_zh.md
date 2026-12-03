# 数值附录与复现

## 冻结输入与分类口径

研究基线为 `80c079cb06851e342c53bb4f9de8271fcf4f3d7d`。脚本校验 `NOMINAL.json` 和 `results/resolved_models.json` 的 SHA-256，运行时逐频对核对阶段时长、节点功耗、资源分配、热导矩阵和热容。硬件、功率、时延和散热边界沿用该基线。

令四种请求去向计数为 $(A-a,a,B-b,b)$，其中 $a,b$ 为分配到 DLA 的每秒 A、B 数量。用四种请求的各资源服务时长乘以计数，即得 CPU 前处理、GPU、DLA、CPU 后处理的平均占用约束。保守峰值功率等于开启空闲与背景功耗、两核同时忙态增量及两个加速器在该配额下各自可能的最大忙态增量之和。平均节点功率将工作阶段时长乘以忙态增量，再叠加开启空闲和背景。稳态温度由冻结热导矩阵 $G$ 解 $G(T-T_a)=P$。分别检查 CPU、GPU、DLA 热点最大值、导热板温度以及 40 W 包络。99°C 后验仅替换 97°C 热点阈值。

| 频率域 / 热阻 | A 最低能耗安全 | B 可换到安全配额 | C 无稳态安全常量配额 | D 非热不可行 |
|---|---:|---:|---:|---:|
| MAXN / 0.75 K/W | 293 | 0 | 36 | 35 |
| MAXN / 1.00 K/W | 219 | 0 | 110 | 35 |
| 原生 40 W / 0.75 K/W | 283 | 0 | 0 | 81 |
| 原生 40 W / 1.00 K/W | 210 | 6 | 67 | 81 |

稳态 A/B/C/D 是负载分类符号，与两类任务名称区分。每个频率域和热阻下有 364 个负载点。上界线连接四个离散 A 率，只用于阅读趋势。`steady_by_opp` 保留每个频率对的计数，`adjacent_quota_ledger` 保留 A40/B72–74 合规方案的逐配额结果。研究基线旧对照的校验适用全部 12 个名义负载点。

## 连续认证的范围

持续流使用 169 个负载 / 平台条件，分别回放两个入口，共 2,918 个候选排程。原生 40 W、1.00 K/W 下的 A40/B73 回放全部 1,034 个合规配额，其余用确定性小菜单。每个候选验证发布、资源占用、实际频率切换和 16.30 秒截止的连续区间。混合流共 48 个条件，得到 144 条方法结果和 480 个分段组合结果。分段枚举只考虑每段保持一个配额，逐窗法可在窗口间更换配额，因此两者允许的排程序列不同。

连续证书以事件区间端点及保守峰值上界判断温限，绘图只抽样展示真实的事件端点温度。由独立增广矩阵指数复算 461 个有限方案，另复算 35 个邻域周期见证。有限方案的双路径判定全部一致，能量重算最大差为 $4.19\times10^{-11}$ J，功率台账中点复核最大差为 $3.56\times10^{-15}$ W。周期诊断先确认相邻两秒的跨界任务、各阶段时间和功率账本可重复，再求热固定点。期满仍满足两类温限的周期状态，才用于历史入口。历史温度从空闲入口积累，前缀任务及频率从同一安全排程重构。没有把平均温度当作真实历史入口。

## 运行命令

在包含冻结平台输入及本目录的仓库根目录运行。环境为 Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 和 Matplotlib 3.10.0。图件使用宋体和 Times New Roman。仓库中的 PNG 为 320 dpi 预览，SVG 保留可编辑文字与矢量图元。绘图脚本同时导出本地矢量 PDF。

```powershell
$study = 'research/jetson_orin32_service_envelope'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:NUMBA_NUM_THREADS = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -m pip install -r research/jetson_orin32_constrained_reference/requirements.txt numba==0.61.2
python "$study/envelope.py" register
python "$study/envelope.py" screen
$scratch = Join-Path $env:TEMP 'orin32_service_envelope_replay'
python "$study/continuous.py" --workers 4 --scratch $scratch
python "$study/verify.py"
python "$study/plots.py"
```

| 文件 | 证据 |
|---|---|
| [登记规则](PROTOCOL_zh.md)、[负载及任务流](REGISTRATION.json) | 非热容量上界、选点规则、两种入口与连续回放范围 |
| [稳态分类](results/steady.csv)、[分频对台账](results/steady_by_opp.csv.gz)、[邻域全部合规配额](results/adjacent_quota_ledger.csv.gz) | 四种分类、配额数、热点与导热板、99°C 后验、功率和裕度 |
| [持续流摘要](results/constant_summary.csv)、[逐配额有限证据](results/constant_candidates.csv.gz)、[周期诊断](results/period_candidates.csv.gz) | 两种真实入口、最大在途数、期限余量、峰值模块功率、连续安全分类 |
| [合法历史](results/certified_histories.json)、[独立有限证书](results/independent_constant.csv)、[独立周期对照](results/independent_period_witnesses.csv) | 入口温矢量、历史命令和在途状态、独立期内与周期复算 |
| [切换对照](results/transitions.csv)、[分段组合](results/segment_plans.csv.gz)、[切换在途任务](results/transition_seams.csv.gz) | 各方法完整配额和频档链、双温限、有限能耗、跨场景继承 |
| [持续流温度点](results/constant_traces.csv.gz)、[切换温度点](results/transition_traces.csv.gz)、[复核摘要](results/validation.json) | 六节点真实事件温度抽样及证据数目校验 |

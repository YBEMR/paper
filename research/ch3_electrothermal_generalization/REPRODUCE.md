# 原平台电热泛化实验复现

[预登记](registration.json)固定仓库、六项研究引用、四条任务流、四节点物理构造和主实验预算。使用隔离检出或干净副本。正式能耗归档为 `b7998513e9712775dfe8e26723ff00dd37eac2d9`，包含已核验的任务流、逐次认证索引和压缩物理事件。电气画像和原热模型读取 `423c9417f3085be7e7f9f78280f3bc52690efaa2` 下的 `research/m1_transient_thermal_quota_20261126/frozen/p1/config`。离线入口按正式能耗归档的运行清单复核这三份文件的 SHA-256，并重验各流的归档哈希。Windows 自动换行可能改动历史文件，应保留冻结文件的字节。

## 共同池和物理检验

需要 Python、NumPy、SciPy 和 Numba。全部离线分析固定为 35°C、80°C、逐请求期限 300 ms。输入中的时刻是精确分数，起点向上取整和截止点向下取整后可能相差 2,999 或 3,000 个 0.1 ms 节拍。

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
python replay_pool.py --energy-checkout /path/to/energy --profiles /path/to/mechanism/frozen/p1/config --output results
python resolve_ambiguous.py --energy-checkout /path/to/energy --output results
python check_bindings.py --energy-checkout /path/to/energy --p1 /path/to/mechanism/frozen/p1 --runtime /path/to/new-binding-runtime --output results
python summarize.py
python historical_dp.py --energy-checkout /path/to/energy --ablation-checkout /path/to/frozen-ablation \
  --source-manifest /path/to/released/historical_dp_sources.csv
python plot.py
python archive.py
python verify_release.py
```

运行入口要求新 `results` 目录。复现时先在空副本中运行，再与发布表核对。制图依赖 Matplotlib 和可用的宋体、Times New Roman。离线逐排程表在 [results/details](results/details)，可直接解压阅读。原始排程、时序事件和历史证书由 `pool_manifest` 中的计划、轨迹和历史证书哈希关联到正式归档。

同映射对照入口复用冻结的 C++ 频率 DP、整数时序重建、耐受 13 节拍预留重试和连续电热证书。它按各流第一重复中最早交付的搜索安全解选取共同起点。四组反馈分别先重算起点温度，再向两臂交付同一设备映射及同一排程。程序记录频档差异、分项能耗、实际安全状态和核函数时间。账本按是否实际执行区分此入口与端到端实验。

```bash
python pair_dp.py --energy-checkout /path/to/energy --mechanism /path/to/mechanism \
  --dp /path/to/m6a_global_frequency_mapping --physical results/physical.json \
  --runtime /path/to/new-dp-runtime --output /path/to/new-pair-results
```

## 正式预算及证据口径

[正式矩阵](results/formal_matrix.csv)列出各模型、流、方法和重复。Base 的 36 次复用冻结正式消融原始逐次表，源 Git blob 为 `07c020906dd095688f796ec6681f53fe08e80c60`。可靠流沿用三次至少两次按时交付。新配置的 312 次登记为未发放。要发放正式端到端批次，运行器需保有原生的 Linux 监督计时语义，并在搜索与最终认证共用同一模型绑定后通过见证复算。四个快速或强耦合变体触发原生 Taylor 认证器常数限制，保留完整物理条件，需先验证扩展证明范围的连续认证实现。不同运行器或执行宿主的 60 秒首解和覆盖数据分别报告。

本次结果把热容扫描下的 250 ms 误差和 1 秒风险排序作为固定连续账本的离线测量。逐窗风险可用于观察预测区分能力。正式搜索中的候选生成、亲本和束剪枝仍需新配置上的正式路径日志。反馈图同时展示共同池和 B100 的历史同起点配对。历史入口按日志的 Git blob 核验 24 份源文件。

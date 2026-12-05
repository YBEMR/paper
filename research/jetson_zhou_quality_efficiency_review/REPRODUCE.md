# 复现与结果字典

从本目录所在仓库的根目录执行。依赖为 Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2。归档包含 `REGISTRATION.json`，冻结平台审查提交为 `9f67dc2d5bd35a44e6f197236c55eea17b8a61d5`。脚本从同仓库 `research/` 载入混合频率、主动搜索及平台审查资产，也支持使用 `--parent-archive` 和 `--active-archive` 明确指向独立只读副本。`evaluate.py` 对冻结 P0、平台关键文件哈希、任务释放数组和历史初态做准入验证。

PowerShell 复现命令如下。输出写回脚本目录，若需保留本轮计时，使用其他 checkout 验证。

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:NUMBA_NUM_THREADS = '1'
$env:NUMEXPR_NUM_THREADS = '1'
$env:NUMBA_CACHE_DIR = Join-Path $env:TEMP 'jetson-zhou-numba'
python -u research/jetson_zhou_quality_efficiency_review/evaluate.py research
```

三种方法在同进程串行执行，公共预热计入预检，方法候选缓存按运行清空。每流三次分别使用不同轮换顺序。`process_time()` 计进程 CPU，`perf_counter()` 计墙钟。Windows 进程 CPU 时钟在本次记录中可见约 15.625 ms 的计时粒度。初始化从方法启动计入，候选生成、规划、频率 DP、热试放、完整认证在各自调用点记时。分项存在包含关系，累计分项也包含达标后的工作。达标时间使用候选证书的交付时间，阈值以冻结 CSV 原值为准，仅补偿 `1e-9` J 的浮点比较误差。达标作为事后统计，算法内部没有使用历史目标、历史配额或历史排程。多数方法自然结束。Wide-Lazy 的 GPU 聚热 B 轻→重三次运行保留预算截断前的最后在位解。

| 文件 | 内容 |
| --- | --- |
| `PREFLIGHT.json` | 几何拟合、共享 GPU、试放撤回、功率积分、有限流与周期流证书正控，以及冻结宽菜单逐项顺序核对 |
| `COMPARISON.csv` | 54 行。持续流请求数包括完整 600 秒；`unscheduled` 计 Zhou 在构造的一秒模板未放入的请求数。没有安全证书时，能耗、温限裕量和对 Zhou 的节能率为空 |
| `QUALITY_TIME.csv` | 每次运行的首份安全解及三种质量目标的首次 CPU 和墙钟交付时间。同一运行的累计阶段耗时重复列出便于筛选 |
| `BUDGET_CURVES.csv` | 六个固定 CPU 截面的安全性、严格达标、最低安全能耗和完成连续认证的数量。自然完成后沿用最后有效结果 |
| `SEARCH_LOG.json.gz` | 逐次候选、映射配额与时钟、时间和安全状态，以及 Zhou 每次试放的窗口、请求位置、虚拟模式与近似峰温 |
| `CONTINUOUS_CERTIFICATES.json.gz` | 按工况、映射和频率去重的六份逐事件连续认证复放结果。有限流记录界及能耗闭合差，持续流记录 600 秒状态和能耗累计、区间包络及不变尾部包络 |
| `MAPPING_REPRICE.json` | 固定每请求设备映射的统一低频、高频及两种共用 DP 复评，按窗口列出 A/B 在三虚拟模式的数量 |
| `AUDIT.json` | 冻结文件标识、累计 CPU、正式求解 CPU、预检 CPU、完整进程墙钟和前序预算 |

复放时通过搜索账本恢复逐请求设备与频率，调用 `explicit_plan` 得到同哈希的真实 FIFO 时序及其事件账本。持续流按入口与重复周期分别恢复时钟，再由冻结 `verify.replay` 检查。原始能耗、覆盖及求解时间的引用以本轮 CSV 为准。

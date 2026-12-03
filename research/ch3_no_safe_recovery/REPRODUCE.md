# 复现与证据说明

基线 A 沿用正式期限实验的 Proposed 入口，包括单中心配额、原路径保留、已有安全解时的调频入口和原能耗区间保留规则。B 通过正式入口运行同一搜索，收到第一份可用于恢复的完整超温证书后，搜索进程最多运行到 55 秒。55 秒前出现安全排程时，仍由正式入口运行调频。恢复阶段从搜索结束开始计时，包括读入候选、按设备映射去重、交接、求解和完整认证，最多 5 秒，整次最多 60 秒。

恢复候选按整机连续峰温上界、完整系统能耗、写后交付时间、排程哈希依次排序。同一种映射只尝试最优先的证书。前三种映射顺序共享预算，任一结果写完并通过期限与热认证即可交付。已恢复的安全排程取完整系统能耗最低者。精确等能耗以哈希决定。两组原有安全分支都继续采用正式入口的能耗区间判定。

任务均使用 35°C 空闲热平衡初态、80°C 温限、冻结的 401 ms 统计尾段和请求 CSV。运行按流和期限分组，A/B 两个单元相邻、每次独立 fork，三次重复轮换先后。每对固定在同一个 Linux 逻辑核，不同流可使用不同物理核。共享祖先进程只预热中性数值内核。60 秒监督器沿用正式期限实验实现，其中包含最多约 18 ms 的进程清理预留。

| 冻结资产 | 提交 |
| --- | --- |
| 第三章 | a38630d8b9e2a025e13992203e64b760b8e33870 |
| 固定映射恢复诊断 | 9c273291ada2949b634c2cce441dbbad472f4483 |
| 正式期限输入、适配器及初始运行环境 | 92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea |

在 Linux x86-64 与 Python 3.12 下，以该实验分支的源码提交为工作目录，使用独立的绝对路径。预检单独记账。正式步骤仅在源码和预检回执一致后签发，并记录 90 个单元。

```bash
p=research/ch3_no_safe_recovery
python -m pip install numpy==2.3.5 scipy==1.17.0 numba==0.63.1 llvmlite==0.46.0 psutil==7.2.2 matplotlib==3.10.8
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
root="$(mktemp -d)"
export FAST_SCRATCH="$root/runtime/scratch" TRANSFER_ROOT="$root/runtime/transfer" WARM_ROOT="$root/raw"
python "$p/setup_runtime.py" "$root/runtime"
python -u "$p/run.py" preflight
python -u "$p/run.py" formal
python "$p/summarize.py" "$WARM_ROOT" "$p/results"
```

预检使用正式期限实验的中性流复验安全分支。两组均在第三份安全证书后交接，以便逐份比较同一组搜索前缀及调频输出。另用独立历史见证验证恢复。历史见证只用于预检，正式进程只接收冻结输入。Linux runner 的处理器、编译器、DP 二进制哈希及软件版本见资源账本。跨机器的 55 秒位置应根据对应机器的实际交付判定。

正式结果中的安全交付按逐次写后记录计数。可靠流要求三次运行均安全。共同可靠流的系统能耗以每流三次中位数比较。配对表同时保留首次安全交付、最终能耗、晚到安全解、触发及实际尝试记录。物理分片按期限和流存储。逐次审计保留全量搜索与调频在线回执，物理档案包含首次与最终安全排程、最佳超温见证、全部恢复提名和按时写出的恢复证书。每份物理证据由计划、连续证书和 31 列热事件轨迹组成。结果的 SHA-256 清单可在 results 目录执行 `sha256sum -c SHA256SUMS` 验证。

# 期限实验复现

## 核对发布数据

在本目录执行。完整校验用 SHA-256 清单逐文件核对实际字节。复核运行会重新记录机器耗时，应在独立副本执行。

```bash
sha256sum -c SHA256SUMS
python verify_inputs.py
python verify_deadline.py
```

三档均有独立的 60 秒求解运行。逐次观察由相对期限、任务流、方法和重复号唯一标识。[登记输入](inputs/requests.csv) · [逐次运行清单](results/tables/census.csv) · [离线核验](results/verification.json)

从逐次清单选取 state 为 success 的一行，在本目录运行下列命令，四个参数依次对应那一行的 deadline_ms、case、arm、rep，第五个参数是此前不存在的输出目录。

```bash
python restore_deadline.py "$deadline_ms" "$flow" "$method" "$rep" "$destination"
```

恢复结果包括 plan.json、该次实际 certificate.json 以及包含 31 列事件与电热状态的 trace.npz。相同排程跨单元亦可能产生不同证书文件，运行级证书哈希用于精确回读。[正式物理归档](results/physical) · [在线写后回执与求解日志](results/audit)

## 输入、版本与预检

本次协议和 36 组正式输入冻结于 `a683b105f4e4b62d1a281b06633039a74fbd25ee`。基础请求来自 `b7998513e9712775dfe8e26723ff00dd37eac2d9`。300 ms 档请求文件与该提交的原件逐字节一致；正式批次仍须按新的 401 ms 尾段重新运行。调用 generate_inputs.py 可重新生成相同的输入字节。verify_inputs.py 直接从原提交取回 12 个 CSV，独立核对 33,120 行的身份、释放、场景、期限和刻度。

[原始运行环境复原](../ch3_formal_energy_evaluation/REPRODUCE.md) · [正式算法登记与静态核验](config/registry_gate.json) · [输入逐流核对](config/input_verification.json) · [冻结适配前的源码常量索引](config/frozen_time_literals.csv) · [期限适配与固定排程物理核验](期限适配与物理核验.md) · [28 份中性入口回执](config/neutral_receipts)

本轮采用 Linux/WSL、实验一冻结的 Python 3.12 数值环境、单线程 BLAS 和同一 DP 动态库。下面为独立复现的执行顺序。新批次使用空的 WARM_ROOT。FAST_SCRATCH 和 TRANSFER_ROOT 指向已经过 runtime_layout.py 校验的运行依赖。Windows 创建的 linked worktree 在 WSL 下还须将 GIT_DIR 和 GIT_WORK_TREE 指向对应的 Linux 绝对路径。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_deadline_new_replication"
bash run_deadline.sh runtime
bash run_deadline.sh input-check
bash run_deadline.sh preflight
```

中性测试分别检查 300 ms／301 ms 历史入口和三个统一 401 ms 尾段的新入口。冻结每次复现实验自己的脚本、身份检查、输入核验和中性证据，取得该提交的完整 SHA 后再启动 756 个正式单元。正式运行器核对冻结文件和防重复签发标记。本批运行器及中性准入冻结为 `c6e3a232af47a28d51c1771c01084268c578df83`。原始执行目录为 `$HOME/ch3_formal_deadline_eval_20261129_v1`。

```bash
bash run_deadline.sh formal --freeze "$frozen_commit"
PYTHONPATH="$FAST_SCRATCH/site" "$FAST_SCRATCH/python/bin/python3" -Bu postprocess_deadline.py "$WARM_ROOT"
```

离线程序从按时写出的交付记录恢复在位解和五个时间截面，整理物理分片、请求级响应、排队等待与分设备驻留，再回读证书、重算配对统计并生成附录。频率和响应图使用实际代表排程。在 Windows 上执行独立绘图与渲染核验。[图件说明](FIGURE_GUIDE.md)

## 资源口径

每档名义预算为 252 × 60 = 15,120 核秒，三档共 45,360 核秒。本批正式进程树实际使用 22,375.667 CPU 秒，756 次计费墙钟之和为 21,133.568 秒，六个物理核并行经过 3,616.852 秒。528 次自然结束，228 次触及 60 秒统一时限，均有真实收据。预检、正式求解、离线处理及图片生成与校样使用各自的账本。28 个实际中性入口全部通过，准入判定生成时累计 704.688 CPU 秒、341.041 墙钟秒；计入最后的证据复制和退出记账后，整步为 705.085 CPU 秒、344.214 墙钟秒。先前的低优先级输入预检曾在宿主监控探针退出，未签发任何正式单元。随后在空闲核上完成物理检查，并用最终轮换顺序的运行器重验。[预检分项账本](results/tables/preflight_resources.csv) · [正式账本](results/budget.json) · [离线账本](results/offline_resources.json)

# 数据入口与复核

使用已经登记的请求文件和固化数值环境。创建新输出位置后执行本目录 run.py。计时从父进程启动该次独立求解开始。普通搜索和遗传路线共享同一个冻结搜索函数，遗传路线在自己的单元首次获得安全证书处转入原遗传流程。每次运行的候选及结果只写入本单元目录。

结果复核不需要重新求解。逐次表与轨迹查找方式见末表。物理证据按原计划字节、证书和双精度事件块无损归档，窗口边界处的共同块按指纹存储。冻结验证器会解包校验计划、证书和完整事件数组的指纹。

## 附表　入口、环境和计量口径

| 项 | 值／文件 |
|---|---|
| 入口 | run.py 经相邻 ch4_independent_final/run.py、ch4_early_direct_confirm/route.py 运行 Ch3/Ch4；其余方法使用 vendor/research/ch3_unified_baseline_evaluation/bench.py。运行时只将 execute、search、genetic 内原 4 处 60 秒常量绑定为本单元预算 |
| 登记输入 | ../ch4_independent_final/registration/cases.json 及 inputs/；运行时逐文件核对 SHA-256 并逐请求核对生成实例 |
| 源码核对 | bench.py Git 对象 0dc6f335e655d7bc1e765886cb9b21d1a56934d9；原遗传算子 1f3c168e569ecef1a14aa14aa0e3b9eeb34fa33a；FIFO 修复 2983660ee3bed956967633e8b5b97ce78ba6e019；文献 experiment.py e90adf61b7bc3261ce34126b41c7efe7d9cc886b、literature.py 0fa0d244a3ead1c58e9ba114569a46344a838b81；输入 adapter.py 8dea819b88ad8dd16485abeb138e69ed76a651e4 |
| 环境 | WSL，Intel i7-10750H。FAST_SCRATCH=/home/admin-user/ch4_inherited312_v1，TRANSFER_ROOT=/home/admin-user/ch4_quota_transfer_v1，WARM_ROOT=/home/admin-user/ch4_unified_efficiency_v1；使用 FAST_SCRATCH/python/bin/python3。OMP、OPENBLAS、MKL、NUMBA 的线程上限均为 1 |
| 隔离 | 公共中性祖先进程预热，按流绑定互不共享物理核的逻辑核，子进程从空状态运行。每个流保守分配 699 核秒并在启动前检查单元剩余额；每波对整批 8400 核秒余额作检查。并发流共享主机频率、内存和存储 |
| 单元回执 | results/audit/Nxx/r复次-方法/receipt.json.gz，时间从 CELL_START 计。独立监督器在硬截止前 18 ms 开始回收，名义截止后的回收时间计入实际墙钟与 CPU |
| 归档与统计 | 正式进程结束后 collect.py 核对物理证据；evaluate.py、verify.py、accounting.py、sensitivity.py、figures.py、appendix.py 离线运行。host_overlap.json 是当时记录的宿主观测件 |
| 物理证据 | results/physical/Nxx/index.json 以计划 SHA-256 建索引；同文件夹各 part-*.tar 保存计划、证书和事件块。运行 python restore.py 流编号 计划SHA 新目录 即可还原并校验排程、证书和连续轨迹 |
| 能耗 | J 为整机能耗点估计，lo、hi 为连续证书区间。时间比较使用首个按时有效的证书；质量达标使用在位证书上界。区间相交归入交叠 |
| 未完成项 | 逐次表 safe、stop、outcome 与 failures.csv 联用；没有已认证结果时 J、目标时刻留空。自然结束时间保留，之后维持最后已交付解至本单元预算 |
| 分项开销 | stage_ledger.csv 记录可核实的互斥时间。completed_dp 是已完成动态规划调用的内部历时；截止时尚未返回的内核留在未归因项。评估与证据写盘可合计，纯写盘时间无独立时钟。known_kernel_s 只含在线日志中有内核时钟的调用，属于 cert_and_write 的子项 |


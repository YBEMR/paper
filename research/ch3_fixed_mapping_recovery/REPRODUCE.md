# 复现固定映射调频诊断

## 冻结来源

| 资产 | 完整提交 |
|---|---|
| 第三章正式算法 | a38630d8b9e2a025e13992203e64b760b8e33870 |
| 200 ms 期限正式实验归档 | 92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea |
| 45°C 环境正式实验归档 | b376f175b3eee9021ba70b28ee60bd167b09e767 |
| A 类占 70% 正式实验归档 | c9bbaf8c50306e01bd648610bdc446bd639d111b |
| 底层物理档案恢复器与主要运行时资产 | 423c9417f3085be7e7f9f78280f3bc52690efaa2 |
| 运行时模型镜像 | fd9b7720f972dd4f61e6942f45f9c70562a6c680 |
| 历史超温见证原档案 | 479f0ce02a1b0d1ed5ba3fd081d647dccec89e12 |

[冻结文件清单](results/source_manifest.json)记录每份原始文件的完整 SHA-256 和 Git 对象所属提交。[候选清单](results/selection.json)记录输入、运行、计划和证书身份，实际历史实验运行器提交见每个候选的 source_commit。原正式实验 SHA-256 清单用于核对原候选表、物理索引与 tar 分片。任务输入与注册表的 SHA-256 逐项相符。

环境温度沿用 45°C 实验的注册边界及空闲热平衡初态。200 ms 工况保留 401 ms 统计尾段，其他两种工况保留 301 ms 尾段。80°C 温限、电热参数、设备画像和频档均沿用冻结来源。

## 只读核验

在本目录执行。证据包内，每个候选目录下的 before 和 after 各自包含原始计划、连续证书和 31 列双精度事件轨迹。候选级耗时、逐请求调档和原 DP 日志见同目录的回执。温度事件数组 events 的起止 tick 位于第 0–1 列，四节点初温、末温、连续上界分别位于第 14–17、18–21、22–25 列。时钟为 0.1 ms/tick。切换记录每行依次是开始 tick、结束 tick、设备编号、原频档和新频档。

~~~bash
sha256sum -c SHA256SUMS
tar -tJf results/evidence/D200-N10.tar.xz
~~~

## 重新运行

使用 Linux x86-64、支持 fork 的 Python 3.12 及 g++。本机 Python 3.12.16、GCC 14.2.0，数值依赖为 NumPy 2.3.5、SciPy 1.17.0、Numba 0.63.1、llvmlite 0.46.0。制图使用 Matplotlib 和思源黑体简体中文，若该字体以 TTC 方式安装，脚本通过 fontconfig 和 fontTools 读取简体字库。

在本目录下，给 RUN 设定一个新建的绝对路径。准备步骤下载且核对固定文件。运行代码会把调用的正式算法源码与原提交核对，在新目录记录实际用时和证据。

~~~bash
export RUN=/absolute/path/to/new_recovery_batch
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
python fetch_frozen.py "$RUN/sources" "$RUN/runtime" "$RUN/work"
python diagnose.py "$RUN/sources" "$RUN/runtime" "$RUN/work" "$RUN/raw" prepare
python diagnose.py "$RUN/sources" "$RUN/runtime" "$RUN/work" "$RUN/raw" preflight
python diagnose.py "$RUN/sources" "$RUN/runtime" "$RUN/work" "$RUN/raw" formal
python package_results.py "$RUN/raw" "$RUN/work" "$RUN/runtime" "$RUN/release"
~~~

跨主机对比先核对候选顺序、映射哈希、证书状态和数值，再看用时。预检严格核对安全排程的原事件网格以及温度、能耗，另要求复现历史超温见证的输出排程哈希。GCC 版本不同可生成不同机器码，本轮的实际二进制哈希已记录。本诊断的正式耗时从预存排程的映射交接开始。

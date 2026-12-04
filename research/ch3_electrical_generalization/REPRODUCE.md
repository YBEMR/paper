# 复现入口

正式运行使用 Ubuntu 24.04、固定版本的 Python 数值依赖和冻结的 C++ DP 源码。构建脚本核对 200 个冻结文件的内容散列，并核对独立穷举台架。预登记、物理检查、准入、实际用时和数据摘要分别归档。

## 电气画像和容量

在本研究目录的父目录可见上一轮的 `ch3_electrothermal_generalization`。从正式运行的日志获得 `FAST_SCRATCH`，其中包含已复核的冻结 P1 文件。下列命令写入全新的目录。

```sh
study=research/ch3_electrical_generalization
native="$FAST_SCRATCH/nt/research/m1_transient_thermal_quota_20261126"
python "$study/electrical.py" --p1 "$native/frozen/p1/config" --output precheck-new
python "$study/necessary_capacity.py" --energy energy --output necessity-new.csv
```

`results/precheck/*.csv` 保留全部合法频档的有理数时长与功耗。空闲功耗变体按最低档重算稳态初温。容量松弛计算共享前后处理的必要占用和两个加速器的连续配额。有限流必要条件以实际期限和跨窗时间计算。

## 候选诊断

能耗档案检出 `b7998513e9712775dfe8e26723ff00dd37eac2d9`。保留四条任务流的 `results/physical/<流>` 和 `results/tables`。通过以下命令复算一条流。可按 SHA 排序的半开下标区间切分，合并时检查候选身份无重复。原 Base 的 1,321 项结果直接引用上轮归档，本次复算四份证书。

```sh
python "$study/pool.py" --energy energy --mechanism "$native" \
  --precheck "$study/results/precheck" --output pool_N02 --flow N02
```

各模型通过相同的事件物理账本计算连续继承和场景重置，因此重置结果是安全误接纳诊断。报告的覆盖率使用连续电热认证。画像变化导致的原排程重建失败保留在逐候选记录。

## 正式求解与固定映射诊断

两项已归档的工作流分别提供 Linux 准入和正式实验。正式单元使用冻结的 `launch_electrical.json`，修复或超额运行需要单列新账本。

```sh
python "$study/formal.py" --energy energy --ablation ablation --output native-check \
  --model Base --verify-only --neutral
python "$study/pairs.py" --energy energy --output dp-diagnostics --model S100
```

固定映射诊断按历史方案 SHA 排序，从每条流选前两份设备映射相异且可时序重建的排程。两种 DP 对同一设备映射及逐请求起点频率独立求解，候选均重新通过原生连续电热证书。另存两个非法时序种子跳过记录。

## 汇总与图件

```sh
python "$study/summarize.py" --directory "$study/results" --output report-tables \
  --jobs "$study/results/hosted_observations.json.gz" \
  --paired "$study/results/paired_observations.json"
python "$study/plot.py" --results report-tables --output figures
```

中文版本使用宋体或已安装的中日韩字体。PNG 为 300 dpi，SVG 使用矢量字形。证书封存代码验证方案散列、原生连续证书和轨迹散列。原生工作流的命令记录及制品索引保存在运行账本。

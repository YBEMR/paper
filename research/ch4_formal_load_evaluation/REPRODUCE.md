# 复现第四章负载实验

使用原冻结 Linux 环境。先把本轮需要的小型输入和核查脚本映射到工作区私有目录。统一版本登记在主分支，第三章负载输入依赖两个不可变提交。若本地 Git 尚未包含这两个对象，可先从原仓库获取这两个提交。

```bash
git fetch --no-tags origin 4d7ed79be863519354ce6f59e46819478e23d740 5c702d0ef8fc1526b930422548fcf7f26ac76316
python -B materialize.py
bash run.sh runtime
bash run.sh preflight
```

使用 `run.sh` 的冻结 Python 环境运行 `hot_preflight.py`、`pack_preflight.py`，完成中性 HOT 真调用及三档轻量恢复检查。需要独立复现实验时，将 `CH4_LOAD_WORK` 指向新的私有目录，冻结自己的预检及源码后，使用新提交开始。每条基础流固定同一个物理核，批后做完整回读、抽样物理恢复并清理该批原始数据。

```bash
bash run.sh formal --freeze <冻结提交>
```

现有发布无需重复求解即可复核。在实验目录执行：

```bash
sha256sum -c SHA256SUMS
python -B analyze.py
python -B report.py
```

使用 Windows 宋体和 Times New Roman 运行 `python -B plot.py`，以 `python -B verify_figures.py` 独立渲染核查。结果目录包括六组双语 PNG／SVG、5／10／15／20 s 和长预算的 30／60 s 截面、全部逐次数据和恢复账本。使用冻结 Python 环境并设置 `FAST_SCRATCH` 可重建关键物理排程，例如 80% 下 N02 首次重复成功时：

```bash
python -B restore.py 80 N02 Ch4 1 <空输出目录>
```

恢复全过程核对 CSV、排程、证书及重新认证轨迹的 SHA-256。原始交付时间始终取正式运行回执和在位记录。物理认证使用原 80 °C 温限。

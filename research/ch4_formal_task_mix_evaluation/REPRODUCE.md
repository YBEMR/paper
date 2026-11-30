# 复现第四章任务类型比例实验

在原冻结 Linux 环境运行。当前实验读取第三章比例输入、槽位表和小型预检证据，历史求解输出无需检出。若本地 Git 尚无引用对象，先从原仓库获取以下冻结提交。

```bash
git fetch --no-tags origin c02cb8ce605f844657ac3cef624a874f33259806 b1be25a65743ae05f1315bab364d990733705d11 c9bbaf8c50306e01bd648610bdc446bd639d111b
python -B materialize.py
bash run.sh runtime
bash run.sh preflight
```

沿用 `run.sh` 中的冻结 Python 环境执行 `hot_preflight.py` 与 `pack_preflight.py`。HOT 中性诊断用较低的分类阈值构造种子并指定提名，实际调频与重新认证使用冻结的 80 °C 模型。正式运行建议用 `CH4_MIX_WORK` 指向新的私有目录。冻结自己的协议和预检后执行：

```bash
bash run.sh formal --freeze <冻结提交>
```

每批四条基础流，同流同核，记录原交付时间。批次归档通过读回及抽样物理恢复后清理原始空间。已有发布归档可直接用以下命令重新分析：

```bash
sha256sum -c SHA256SUMS
python -B analyze.py
python -B devices.py
python -B report.py
```

`devices.py` 只读取真实安全证书，按能耗中位数距离选取每流每法代表。使用冻结画像的对应 kind、设备和频档时长计算 GPU/NPU 占用及按类型分配比例，输出流级和配对汇总。完整时域含 301 ms 尾段。

设置冻结环境的 `FAST_SCRATCH`，可对任意已保留安全排程离线恢复准确的证书和轨迹。下面命令以 30% 下 N02 第一复次为例。

```bash
python -B restore.py 30 N02 Ch4 1 <空输出目录>
```

使用 Windows 宋体和 Times New Roman 运行 `python -B plot.py`，再用 `python -B verify_figures.py` 独立渲染检查六组双语 PNG／SVG。异构设备表不需要新增求解。

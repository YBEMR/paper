# 复现第四章任务期限实验

使用原冻结 Linux 数值环境。若工作区缺少期限输入来源对象，先获取以下三个冻结提交，再从其中读取小型输入和核查文件。历史结果目录无需检出。

```bash
git fetch --no-tags origin a683b105f4e4b62d1a281b06633039a74fbd25ee c6e3a232af47a28d51c1771c01084268c578df83 92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea
python -B materialize.py
bash run.sh runtime
bash run.sh preflight
```

使用 `run.sh` 的原冻结 Python 执行 `hot_preflight.py` 及 `pack_preflight.py`。HOT 中性诊断设置低分类阈值并指定种子提名，实际末段调频和重新认证仍使用 80 °C 模型、注册的真实期限和 401 ms 能耗尾段。新实验可以用 `CH4_DEADLINE_WORK` 指向独立工作目录，冻结当前源码与预检后启动。

```bash
bash run.sh formal --freeze <冻结提交>
```

每批以四条基础流为默认，按流固定物理核。完成回执核验、压缩与抽样连续物理恢复后清理批次原始文件。历史 300 ms／301 ms 结果仅用于预检回归。现有归档的重新统计不需要运行求解器：

```bash
sha256sum -c SHA256SUMS
python -B analyze.py
python -B behavior.py
python -B report.py
```

`behavior.py` 从最终安全证书中选取代表排程，只写流级响应、等待、余量、四节点温度和频率驻留汇总。用 Windows 宋体和 Times New Roman 执行 `python -B plot.py`，随后用 `python -B verify_figures.py` 独立渲染复核六组双语图。设好 `FAST_SCRATCH` 并使用冻结 Python 后可离线恢复保留的排程，例如：

```bash
python -B restore.py 200 N02 Ch4 1 <空输出目录>
```

这条示例对应存在最终安全证书的复次。恢复校验输入、排程、证书和完整连续轨迹的哈希，原始计时以当次正式交付记录为准。

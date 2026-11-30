# 复现核心机制消融

本轮沿用第四章统一效率实验的 12 条标准任务流及 301 ms 能耗尾段。主分支统一登记核对第三、四章正式函数，独立验证分派核对 A、B、C、R 的真实内层参数。

```bash
bash run.sh runtime
bash run.sh preflight
bash run.sh formal --freeze <本轮准入冻结提交>
```

复现时为 `CH4_ABLATION_WORK` 设置新的工作目录，准入使用已冻结的中性正常、迟交、超时及异常机制。正式批次从空排程开始，每条流固定一枚物理核，回执和连续物理证书回读后才清理临时轨迹。

本轮发布可以直接复核，无需求解新排程。

```bash
sha256sum -c SHA256SUMS
python -B analyze.py
python -B report.py
```

冻结 Python 环境执行 `verify_release.py` 检查压缩计划及证书，并抽样恢复实际轨迹。对成功的 N02、完整第四章第一重复，可用 `python -B restore.py N02 C 1 <空输出目录>` 验证最后在位解，`--step 0` 指向首解。真实计时取交付记录。中英文图由 `python -B plot.py` 生成，用 `python -B verify_figures.py` 独立渲染核对。

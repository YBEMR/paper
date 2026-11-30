# 实验复现

在原冻结 Linux 环境，以独立工作目录执行以下命令。正式运行前确认主分支登记及检查程序，核对三温用同一套 CSV，并以新的提交冻结本地预检证据。已有发布归档可直接复核与分析。

```bash
bash run.sh fixed
bash run.sh preflight
```

按 `run.sh` 中的冻结环境设置通过同一个 Python 执行 `hot_preflight.py` 和 `pack_preflight.py`。HOT 中性预检为触发实际分支，在种子认证处设置测试判定阈值并固定提名，随后用原 80 °C 模型调频和再认证。保持正式工作目录为空，冻结协议和新生成的准入证据后运行：

```bash
bash run.sh formal --freeze <冻结提交>
```

运行入口复用前一轮已验证的交付时钟、三种算法分发和轻量归档。工作区供 Windows 和 WSL 共享时，以 WSL 可读的 Git 路径运行源码冻结校验。允许通过 `CH4_AMBIENT_WORK` 设置新的私有工作目录。每批四条流，同流固定一个物理核。转入下一批前完成当前批压缩、读取验证和清理。

完整性核查及分析在实验目录执行：

```bash
sha256sum -c SHA256SUMS
python -B analyze.py
```

使用冻结环境的 Python、NumPy 和 `FAST_SCRATCH` 恢复排程。例如 N02 在 25 °C 下首次重复成功时可执行：

```bash
python -B restore.py 25 N02 Ch4 1 <空输出目录>
```

恢复程序核对排程、认证和再生成的轨迹哈希。原始计时始终取归档时间戳。代表流 N02、N08、N12 可从归档直接取回保留的真实在位轨迹。使用 Windows 宋体和 Times New Roman 运行 `python -B plot.py` 生成六组图，各有中英文 PNG 和 SVG。图内时间为求解交付时间，覆盖和质量分母见附录和 CSV。

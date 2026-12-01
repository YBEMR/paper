# 实验七复现

运行目录包含协议、时间适配、准入证据和正式归档。配置 A10/A20/A30 为第三章短预算版，C10/C20/C30 为对应第四章版，R60 为统一长预算参照，C20E1/C20E5 为20秒下的两种提前调频上限。C20同时用于两组比较。

## 重跑

在独立检出中沿用冻结数值环境。为 `CH4_PARAMETER_WORK` 设置新的 WSL 工作目录，保留项目卷及系统卷的物理余量。每轮预检更新本轮准入证据。核对主分支版本登记、重新冻结执行文件和准入输出后，把新冻结提交传给正式运行器。

```bash
bash run.sh runtime
bash run.sh preflight
bash run.sh formal --freeze <本轮准入冻结提交>
```

第一个命令核验冻结运行时。预检运行独立中性算例及诊断夹具。正式运行从空排程独立签发324个实验单元，固定每流核位并轮换顺序，按批验收压缩包、恢复证书和清理本轮原始轨迹。所有正式配置使用同一实测交付时钟。

## 复核已发布的结果

先在冻结物理环境中校验发布包、重算统计及恢复证书。

```bash
sha256sum -c SHA256SUMS
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export PYTHONPATH="$FAST_SCRATCH/site"
"$FAST_SCRATCH/python/bin/python3" -B analyze.py
"$FAST_SCRATCH/python/bin/python3" -B verify_release.py
"$FAST_SCRATCH/python/bin/python3" -B report.py
```

在提供宋体、Times New Roman 及既有 SVG 独立渲染器的运行环境中重新制图和检查。

```bash
python -B plot.py
python -B verify_figures.py
```

恢复指定流与配置的第一重复最终安全排程，目标目录需为空且尚未建立。加 `--step 0` 可恢复首个安全排程。

```bash
python -B restore.py N02 C20 1 <新目录>
```

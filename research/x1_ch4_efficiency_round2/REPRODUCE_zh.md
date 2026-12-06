# 第二轮复现说明

在独立研究分支的 `research/x1_ch4_efficiency_round2` 目录运行。冷测每次启动一个独立 Python 进程。热测每个任务族、每个方法启动一个进程，完成一次不计入样本的预热求解后按给定顺序连续运行。各任务重新建立日历并核验入口，电气画像固定。样本为同机串行观测，环境是 Windows、Intel Core i7-10750H、Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1 和 Numba 0.61.2。绘图用 Matplotlib 3.10.0。

## 用已提交回执重建和复认证

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
python -B -X utf8 analyze_round2.py $X1 --published data/receipts --output rebuilt
python -B -X utf8 "$R1/verify.py" $X1 --receipts data/receipts --output rebuilt/verification.json
python -B -X utf8 figures.py --data rebuilt
```

[逐条件与每次重复](data/conditions.csv)记录最后可交付证书、首次安全、五档容差的首次达标、搜索记账与软超时。[逐预算数据](data/time_by_run.csv)保留每次观测在预算内的结果，[分母与达标时间](data/time_summary.csv)按方法聚合。[逐证书事件](data/events.csv.gz)用于重建时间—能耗曲线，[决策事件](data/decisions.csv)用于核对容量扩展、保留调频时间、热恢复和下界剪枝。[交付回执](data/receipts)保存去重后的可交付排程、入口及原证书属性。[回执哈希](data/receipt_sha256.json)与[复认证结果](data/verification.json)用于完整性核对。[消融一致性检查](data/mechanism_checks.csv)展示逐证书及提名比对。

## 重做计时实验

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$Panel = @('loose','PHHI@49.6','PHHI@49.55','ratio_8','four_mix_8','tight')
$Flow = @('loose,four_mix_8,loose,four_mix_8,tight,tight', 'PHHI@49.6,ratio_8,PHHI@49.55,ratio_8,PHHI@49.6,PHHI@49.55')
python -B -X utf8 "$R1/study.py" $X1 --cases $Panel --repeat 2 --output raw_cold_baselines
python -B -X utf8 experiment.py $X1 $R1 --mode cold --cases $Panel --arms combined --repeat 2 --output cold_fixed
python -B -X utf8 experiment.py $X1 $R1 --mode flow --sequence $Flow --arms frozen reuse cheap late early combined --output flow_fixed
python -B -X utf8 experiment.py $X1 $R1 --mode cold --cases loose 'PHHI@49.6' --arms early combined --budgets 10 13 --repeat 2 --output cold_dynamic
python -B -X utf8 experiment.py $X1 $R1 --mode flow --sequence $Flow --arms late early combined --mix-budgets --budgets 1.5 4 --output flow_dynamic
python -B -X utf8 experiment.py $X1 $R1 --mode flow --sequence 'loose,four_mix_8' 'PHHI@49.6,ratio_8' --arms restart progressive adaptive hot approx dp_audit --output mechanism
python -B -X utf8 analyze_round2.py $X1 raw_cold_baselines cold_fixed flow_fixed cold_dynamic flow_dynamic mechanism
```

`frozen`、`reuse`、`cheap`、`late`、`early` 对应第一轮的冻结第三章、等价复用、低成本前缀、扩展后调频和提前调频。`restart` 在每层重建第二轮局部缓存，`progressive` 在层间复用，`adaptive` 加入自适应安全调频，`hot` 加入提前热恢复，`combined` 再加入账本与轨迹复用、DP 裁剪和严格下界剪枝，`approx` 对照 0.25% 近似剪枝。`dp_audit` 在相同调频输入上同时运行原 DP 和约简版，断言数组和目标值相同。固定搜索按统一上限比较，`cheap` 保留第一轮自己的低成本上限。实际检查数遵循各方法的去重、可行性和候选池内停止规则，逐条记录。

预算为空的运行用于固定搜索与事后时间截面，表中记作 `trajectory`。使用 `--budgets` 获得独立限时运行，表中记作 `budgeted`。同一进程的不同任务可以共享模块与特化，但仍单独分配每条流的墙钟预算。第一轮短预算对照使用原型的软停逻辑，调频名额规则沿用第一轮。组合原型还使用剩余预算反馈改变扩展与提名。墙钟包含该运行口径下的入口准备和求解，文件序列化在计时外。未在期限前获得安全证书的样本无交付能耗。

# 复现实验

## 1　版本与运行条件

检出 `YBEMR/paper` 的 `codex/x1-ch3-budget-structure-20261215` 分支。保留相邻的 `research/x1_ch3_core_candidate_20261214` 和 `research/x1_ch3_progress_20261205`。下面命令的工作目录为本研究目录。项目采用 UTF-8 和 LF，验证逐字节指纹时应关闭检出期间的自动换行转换。固定基准为 `1e9231485906af8860b72158d0994e4cb42b14a8`。

本次主机为 Windows 11，Intel64 Family 6 Model 165 Stepping 2，Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2。使用 Python 安装的主包目录，`-I -S -B -X utf8` 隔离用户目录、自动站点加载和字节码缓存；工作进程显式加载对应解释器的包目录，BLAS、OpenMP、Numba 等线程数设为 1。必须启用断言。求解、计数与复核在本机进行，不读取任何网络输入。本次数据来自锁定提交。`common_io.py` 优先定位相邻 Core 目录，另支持本次 Windows 工作区的嵌套目录。

`core_hashes.json` 给出检查的 28 个算法文件，`protocols/accepted_evidence.json` 固定已验收数据指纹。原始研究子目录的 `manifest.json` 覆盖完整交付文件，除清单自身外均列出 SHA-256 和字节数。每个证据包另有独立 JSON 索引，逐项记录解压后的 SHA-256。

## 2　最快核验方式

先在干净检出的研究目录中核对文件。以下命令按 PowerShell 7 书写。任一步有异常应停止检查错误，以免把失败当作通过。

```powershell
python -I -B -X utf8 -c "import pathlib,json,hashlib; paths=json.loads(pathlib.Path('manifest.json').read_bytes())['files']; assert all(hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()==v['sha256'] for f,v in paths.items()); print(len(paths))"
python -I -B -X utf8 tools/archive.py
python -I -B -X utf8 tools/tables.py
python -I -B -X utf8 tools/regression.py
python -I -B -X utf8 tools/diagnose.py
python -I -B -X utf8 tools/cold.py --tables
python -I -B -X utf8 tools/figures.py
```

无参数 `archive.py` 校验所有包和内部文件，解包到 `evidence/<stage>/`。原包不动，已存在且内容不同的副本会报错。汇总命令不执行新搜索。`diagnose.py` 校验种子和提名、前缀顺序、恢复规则、证书预算及获胜路径。`cold.py --tables` 用前三次原始结果重新判断哪些试验需要追加，缺轮次会报错。

以下两步分别重建双场景菜单前缀和独立电热轨迹，均不重跑整套求解。新机器的舍入或软件版本差异应单独审计。

```powershell
python -I -S -B -X utf8 tools/pair.py
python -I -S -B -X utf8 tools/verify.py
python -I -B -X utf8 tools/diagnose.py
python -I -B -X utf8 tools/conclude.py
```

`verify.py` 按画像隔离进程，重新构造完整日历与热历史，按排程哈希加载整数矩阵，按同一输入和排程合并重复结果。它调用时序检查和账本，独立求解每个事件的增广矩阵指数，按无穷范数界递归细分。它不调用求解器的 `evaluate` 来完成独立积分。`conclude.py` 仅在全套材料齐备后更新报告的计时段、复核段、决策与清单。

## 3　重新运行求解

使用另一份干净检出，**不要先解包**。归档包是 Git 中的原始证据，重新运行时先在复现实验副本中把 `evidence` 改名，避免打包时覆盖旧数据。以下命令不应在原始证据目录中反复执行。批处理会跳过已有的逐项回执，未解包的归档不会被当作已完成。

```powershell
Rename-Item -LiteralPath evidence -NewName original_evidence
$study = Get-Content -LiteralPath design.json -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($caseName in $study.focus) {
    python -I -S -B -X utf8 algorithm/reference.py $caseName
    if ($LASTEXITCODE -ne 0) { throw $caseName }
}
python -I -S -B -X utf8 tools/batch.py budget
foreach ($stage in @('links','mapping','unified','extra','nomination','blind')) {
    python -I -S -B -X utf8 tools/batch.py $stage 2
    if ($LASTEXITCODE -ne 0) { throw $stage }
}
python -I -B -X utf8 tools/tables.py
python -I -B -X utf8 tools/regression.py
python -I -S -B -X utf8 tools/pair.py
python -I -S -B -X utf8 tools/cold.py
python -I -S -B -X utf8 tools/verify.py
python -I -B -X utf8 tools/diagnose.py
python -I -B -X utf8 tools/figures.py
python -I -B -X utf8 tools/archive.py reference budget links mapping unified extra nomination blind cold
python -I -B -X utf8 tools/conclude.py
```

`protocols/gate_pre_holdout.json` 指明已锁定的 C0 决策，复现不从留出结果重新选参数。批处理数字 2 允许两个不同输入的质量进程并行。正式计时只运行 `cold.py`，不要并行另一个求解任务。驱动轮流出场，重启时只补尚未归档的轮次。冷进程包含首次 JIT，未清理系统磁盘缓存。程序比较算法内部求解时长，解释器启动、导入、核对历史与压缩文件不在表内。已计入的生成、回放和记录计数有少量研究驱动开销，不能用作原入口严格的端到端服务延迟。不同硬件和不同边界不放在一起排名。

要单独运行一个试验，选择新的阶段名，避免重写原记录。下例将整个 `four_mix_8` 的联选组写入 `evidence/example/`。此命令只做质量求解。离线独立名次追踪在 `links` 阶段启用。

```powershell
$variants = (Get-Content -LiteralPath protocols/links.json -Raw | ConvertFrom-Json).four_mix_8
$payload = ConvertTo-Json -InputObject $variants -Depth 10 -Compress
python -I -S -B -X utf8 algorithm/execute.py example four_mix_8 $payload
```

## 4　如何读原始回执

- 每个 `*.tar.xz` 中的成员均为 JSON。`case` 保存完整输入；`input_sha` 包括工况名等登记字段，`jobs_hash` 对应逐请求日历。历史 `full_input_hash` 使用原规范化物理参数与日历，忽略显示名称，两类哈希作用不同。
- `menus` 按场景保存配方原坐标。`runs` 保存每种算法的完整配置、各阶段计数、停止原因、耗时、种子、提名及调频输出哈希。`trace` 以内容哈希共享相同轨迹。每项为来源、代理值、原配方坐标、回放标志、全频档串哈希、设备串哈希和合法排程哈希。`dup` 在坐标去重处停止，`same_clock` 跳过重复频档串，`failed` 表示时序不通过，`first` 和 `other` 分别为某映射首份与后续合法配方。
- `certificates` 按排程哈希记录认证，`plans` 保存本输入各版本最终赢家的每请求频档、开始 tick、结束 tick。原入口回执与对应 C0 赢家通过哈希相连。`mapping_outcomes.csv` 逐次保留调频输入与输出，即使某次与另一变体共用缓存。
- `quality_cache_not_comparable` 的时间只用于溯源。同一输入内不同变体复用已经获得的局部菜单、同一排程证书和同一初始排程的调频结果。计时结论只引用 `serial_cold`。`certs` 是该版本需用的不同排程证书数。`new_cert`、`new_dp` 为这个进程实际新增的计算。`evaluations_including_trace` 是按冷执行路径计算的证书评价数加轨迹重取。
- `C0` 在提名表中即 P4。`all_diag` 只作诊断。`panel_summary.csv` 按输入等权，面板间存在交集，不能再把各面板相加。`pair_scope.csv` 是等价性证明范围，`regression.csv` 明示历史复用和本轮交叉核验，不表示每种新算法跑了 127 次。

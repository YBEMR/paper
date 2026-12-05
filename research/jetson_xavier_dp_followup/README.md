# Xavier 固定映射频率 DP 后续诊断

本目录的 CSV 由本地 xavier_dp_followup_reproduction.zip 原始 JSON 提取，不是完整原始归档。基准和环境沿用 ../jetson_xavier_followup/README.md；固定 DLA 配额 (233,16)，原 DP 2 ms 后处理预留，GPU 逐请求两档调频。原 DP 不以 96% 资源占用预筛为硬约束，严格 96% 另作敏感性研究。

- load_scan.csv：load_results.json 全部 16 条记录的主要字段，466–480 请求/s，去除完整路径和重复误差字段。
- matched_witnesses.csv：matched_results.json 全部 6 条记录的主要字段，470 请求/s，高频请求位置从 1 开始，含 600 s 证书。
- global16.csv：global16_results.json 两条方法的主要字段，16 s 优化及重复 600 s、周期稳态认证。
- 470 请求/s 有限路径扫描 3156 条不同路径，2066 条通过时序检查；端点筛查不等于连续峰温认证。472 扩展扫描未完成，不能判为不可行。
- 16 s 安全证书不等于长期安全；没有求解 600 s 全局最优问题。完整 ZIP、源程序和全量 JSON 暂未提交，参见 ../jetson_xavier_followup_archive/README.md。

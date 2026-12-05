# Xavier 冻结模型高负载探索

本目录是从本地 xavier_followup_reproduction.zip 中提取的关键结果表，不是完整复现包。基准为 63548b0ca133dbe5550b4eb6430548ec5f173c7f，合法暖态来自 a5084f1404f288b0ae349a71d8821122cbe91974。GoogleNet/ResNet50 1:1，GPU 900/1377 MHz，DLA 固定，35°C 环境、35 ms 期限、80°C 结区及 TTP 温限，0.1 ms tick。独立条件仿真，不是实机。

- load_boundary.csv：从 xavier_screen.json 选取 454–464 请求/s、三个 B 型热网络的平均功率筛查结果。total/safe 对应原 96% 预筛，三种模型共用候选域，不能把 III 解释为真实任务全域不可行。n 是单类到达率，requests_s=2n。
- warm_replay.csv：从 xavier_warm.json 选取全部 Hnear 记录，466/468 请求/s，各两条混合频率路径，16/60/120/300/600 s。
- 96% 预筛放宽至 100% 仅为单独诊断；混合频率模式为有限候选搜索，不是全局最优证明。
- 完整 ZIP、源程序和全量 JSON 暂未提交，参见 ../jetson_xavier_followup_archive/README.md。

# Xavier 后续研究归档（2026-12-05）

本分支从 codex/jetson-xavier-hot-history 的冻结提交 a5084f1404f288b0ae349a71d8821122cbe91974 派生，保留原参考模型、正式 P1 第三章、第四章和 main。仅新增独立研究结果。

| 研究阶段 | 归档目录 | 本次提交范围 |
| --- | --- | --- |
| 高负载、混合频率与暖态 | ../jetson_xavier_followup | 两个从原始 JSON 提取的关键结果表及口径 |
| 原 DP 与频率时序诊断 | ../jetson_xavier_dp_followup | 三个从原始 JSON 提取的结果表及口径 |
| 热模型降阶 | ../jetson_xavier_thermal_reduction | 原始中文报告及完整 case_summary、flips、ranking CSV |
| 热风险引导频率修复 | ../jetson_xavier_frequency_repair | 原始中文报告及完整 summary CSV |

后两阶段六个文件的 Git blob SHA-1 已与本地原件逐字节匹配。前两阶段 CSV 明确是提取的关键字段，不是全量原始数据。

## 原始复现包清单

本地四个 ZIP 已通过 ZIP CRC 校验。当前 GitHub 连接不能直接读取本地二进制包，故以下 ZIP **尚未上传到 GitHub**；也未提交其全部程序、JSON、日志。保留校验信息用于后续补齐，不能将此分支宣称为完整可独立重跑的复现资产。

| 原始 ZIP 名称 | 字节 | SHA-256 |
| --- | ---: | --- |
| xavier_followup_reproduction.zip | 50687 | d96e059746dab556b2612bd6e5cd59bf39f36d32d5d53226bb1c913113e16f82 |
| xavier_dp_followup_reproduction.zip | 100146 | b70eb5d9db222fca0c4132306c94da45eac6c951705d1f8974078676b5cff61b |
| xavier_thermal_reduction_reproduction.zip | 1905932 | baf1bd619932d3d90fc5ffeae60ebb9d5c80e1af271cf1f3bf4db1a4c584fe81 |
| xavier_frequency_repair_reproduction.zip | 429308 | 718bfa0f66bb540f3533c33b4eb91b0aa436c27d7f20ee97784fb99236f0ffa3 |

研究结论限于冻结的 Xavier 条件参考仿真，未完成实机标定、P1 回归、独立留出验证或等墙钟预算验证。建议优先扩大映射候选域，之后研究仍超温的固定映射的有预算频率时序修复。

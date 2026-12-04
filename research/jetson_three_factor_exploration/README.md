# 复现

先在 YBEMR/paper 仓库打开本研究目录。使用 Python 3.12、NumPy、SciPy、Numba 与 Matplotlib，绘图需安装宋体和 Times New Roman。冻结输入及依据见 [预登记](REGISTRATION.json) 和 [设计说明](PROTOCOL_zh.md)。已有数据由冻结仓库引用。

从本目录运行以下本地命令。

~~~sh
python offline.py physics.py
python offline.py steady_only.py
python offline.py dp_native.py
python offline.py single_receipt.py
python offline.py figures.py
~~~

各脚本独立写入 results。离线入口拒绝 Python 出站套接字。对固定入口切换时，连续复放保持实际释放和事件在原时间轴上的位置。热重置诊断只清除模型热状态。物理能耗按整个系统功率积分。六节点模态和第二套矩阵指数核查采用相同电气账本。探索参数使用冻结配置，不覆盖旧资产。

完整预算实验的入口是 `python offline.py screen.py` 和 `python offline.py campaign.py`。本次环境的自动审批阻塞了这两个批次。代码对应已登记的条件，没有完整批次回执。端到端对照采用既有 Orin 一秒窗口适配器的解析配额、均匀交织、跨窗口热风险和多特征路径保留，并接入逐任务原生调频及共同连续认证。原 P1 平台的整套正式二进制与平台特定时序重组不属于本归档的已验证实现。

各频率状态的参数、GPU 开启状态温度系数、数值残差与邻域数据见 [结果目录](results)。中英文 PNG/SVG 均由脚本生成。图 6 需要完整批次的真实结果，当前目录略去该图。

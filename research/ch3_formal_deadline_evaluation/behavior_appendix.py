"""Append the fixed-cohort device and deadline diagnostics to the numeric appendix."""
from deadline_data import data
from appendix_ambient import fmt,grid


def append_behavior(lines):
    lines.extend(["## 固定共同流上的实时性与调度行为",
      "每种方法固定其三档期限均可靠的流，先从每个流的实际代表排程计算，再对流等权。表中响应和等待为流内请求均值。请求响应从原始释放时刻起算，包含释放对齐到 0.1 ms 刻度的微小等待。一个请求由前处理、推理、后处理三个阶段组成。"])
    rows=[r for r in data("fixed_behavior") if r["cohort"]=="fixed_three"]
    grid(lines,["期限 ms","方法","固定流数","响应 ms","响应/期限","排队等待 ms","平均余量 ms","中位余量 ms","最小余量 ms","余量/期限"],
       [(r["deadline_ms"],r["arm"],r["n"],*[fmt(r[k]) for k in ("mean_response_ms","mean_response_ratio","mean_wait_ms",
          "mean_deadline_slack_ms","median_deadline_slack_ms","min_deadline_slack_ms","mean_slack_ratio")]) for r in rows])
    grid(lines,["期限 ms","方法","固定流数","GPU分配比例","NPU分配比例","CPU均频 GHz","GPU均频 GHz","NPU均频 GHz","最后完成 ms"],
       [(r["deadline_ms"],r["arm"],r["n"],*[fmt(r[k]) for k in ("gpu_fraction","npu_fraction","cpu_mean_residency_GHz",
          "gpu_mean_residency_GHz","npu_mean_residency_GHz","last_finish_ms")]) for r in rows])
    lines.append("各设备频档驻留拆为计算活动、空闲和切换。CPU 的频域活动时长取两核活动区间的并集，单核活动与空闲另见逐设备表。切换期按完成前旧档登记。")
    grid(lines,["期限 ms","方法","CPU最低档占比","GPU最低档占比","NPU最低档占比","CPU1活动 s","CPU2活动 s","GPU活动 s","NPU活动 s"],
       [(r["deadline_ms"],r["arm"],*[fmt(r[k]) for k in ("cpu_lowest_opp_fraction","gpu_lowest_opp_fraction",
          "npu_lowest_opp_fraction","cpu1_active_s","cpu2_active_s","gpu_active_s","npu_active_s")]) for r in rows])
    lines.extend(["[逐设备活动、空闲和切换时间](results/tables/device_activity.csv) · [典型流逐段频档](results/tables/typical_frequency.csv)",""])

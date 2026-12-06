"""Integer weighted-work certificate for a scene with a common relative deadline."""
def witness(case, durations):
    gpu=durations[:,:8].min(axis=1)
    dla=durations[:,8:].min(axis=1)
    seconds=case["scene_s"]
    capacity=(seconds*10000+case["deadline_ms"]*10)*1000
    for index,counts in enumerate(case["counts"]):
        for weight in range(1001):
            work=sum(int(n)*seconds*min(weight*int(g), (1000-weight)*int(d))
                     for n,g,d in zip(counts,gpu,dla))
            if work>capacity:
                return dict(scene=index,gpu_weight=weight,dla_weight=1000-weight,
                            weighted_tick_demand=work,weighted_tick_capacity=capacity)
    return None

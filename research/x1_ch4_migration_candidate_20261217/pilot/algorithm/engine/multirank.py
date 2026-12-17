"""Ordered recipe products for consecutive scenes using the frozen average-power score."""
import heapq
import math
from time import perf_counter

import numpy as np
from scipy.linalg import expm
import evaluate


class RankedPaths:
    """A reusable lazy iterable. Complete paths have the same key as exhaustive sorting."""
    def __init__(self, menus, plant, initial, seconds, arm):
        self.initial = np.r_[initial, 1., 0.]
        self.thermal_cap = arm == "Niknafs-based"
        reference = arm in ("Reference", "CAuWS-based")
        cache = {}
        self.blocks = []
        for menu in menus:
            matrices, indices = [], []
            for index, recipe in enumerate(menu):
                if recipe not in cache:
                    power, slope = evaluate.average(recipe)
                    model = np.zeros((10, 10))
                    model[:8, :8] = (-plant.K + np.diag(plant.beta * slope)) / plant.C[:, None]
                    model[:8, 8] = power / plant.C
                    if not reference:
                        model[9, :8] = plant.beta * slope
                    model[9, 8] = power.sum() + .3
                    M = expm(model * seconds)
                    if reference:
                        M[9] = 0
                        M[9, 8:] = [(power.sum() + .3) * seconds, 1.]
                    physical = max(np.linalg.solve(plant.K, power)[evaluate.px.obs]) <= 45 + 1e-9
                    cache[recipe] = M, physical
                M, physical = cache[recipe]
                if arm != "CAuWS-based" or physical:
                    matrices.append(M)
                    indices.append(index)
            self.blocks.append((np.asarray(matrices), indices))
        self.size = math.prod(len(idx) for _, idx in self.blocks)
        if not self.size:
            return

    def __iter__(self):
        return self.iter_until(math.inf)

    def iter_until(self,deadline):
        if not self.size:return
        heap=[(0.,(),self.initial)]
        end=len(self.blocks)
        while heap and perf_counter()<deadline:
            score,path,z=heapq.heappop(heap)
            depth=len(path)
            if depth==end:
                yield (score,*path)
                continue
            mat,idx=self.blocks[depth]
            for j,child in enumerate(mat@z):
                if self.thermal_cap and max(child[evaluate.px.obs])>45:continue
                if depth+1==end:key=round(float(child[9]),10)
                else:
                    r=child
                    for m,_ in self.blocks[depth+1:]:
                        r=(m@r).min(axis=0)
                    key=round(float(r[9])-1e-11*max(1.,abs(r[9])),10)
                heapq.heappush(heap,(key,path+(idx[j],),child))

def rank_scenes(menus, plant, initial, seconds, arm):
    ranked = RankedPaths(menus, plant, initial, seconds, arm)
    return ranked, {"recipe_product": math.prod(map(len, menus)),
                    "product_after_steady_filter": ranked.size}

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
        # Shift each stage to a reachable componentwise floor. Positive transition
        # matrices propagate this floor even when different rows attain their minima.
        floors = [self.initial.copy()]
        for matrices, _ in self.blocks:
            floors.append((matrices @ floors[-1]).min(axis=0))
        self.floors = floors
        self.slopes = [None] * (len(menus) + 1)
        self.values = [None] * (len(menus) + 1)
        self.slopes[-1] = np.eye(10)[9]
        self.values[-1] = floors[-1][9]
        for i in reversed(range(len(menus))):
            matrices = self.blocks[i][0]
            slope = self.slopes[i+1]
            self.slopes[i] = np.min(slope @ matrices, axis=0)
            residual = (matrices @ floors[i] - floors[i+1]) @ slope
            self.values[i] = self.values[i+1] + residual.min()

    def __iter__(self):
        return self.iter_until(math.inf)

    def iter_until(self, deadline):
        if not self.size:
            return
        heap = [(0., (), self.initial)]
        end = len(self.blocks)
        while heap and perf_counter() < deadline:
            score, path, state = heapq.heappop(heap)
            depth = len(path)
            if depth == end:
                yield (score, *path)
                continue
            matrices, indices = self.blocks[depth]
            states = matrices @ state
            for j, child in enumerate(states):
                if self.thermal_cap and max(child[evaluate.px.obs]) > 45:
                    continue
                if depth+1 == end:
                    key = round(float(child[9]), 10)
                else:
                    suffix = self.values[depth+1] + (child-self.floors[depth+1]) @ self.slopes[depth+1]
                    # Conservative roundoff allowance on partial paths only.
                    key = round(float(suffix) - 1e-11 * max(1., abs(suffix)), 10)
                heapq.heappush(heap, (key, path+(indices[j],), child))


def rank_scenes(menus, plant, initial, seconds, arm):
    ranked = RankedPaths(menus, plant, initial, seconds, arm)
    return ranked, {"recipe_product": math.prod(map(len, menus)),
                    "product_after_steady_filter": ranked.size}

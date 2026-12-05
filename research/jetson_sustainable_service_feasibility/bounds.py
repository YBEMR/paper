"""Necessary finite-horizon heat storage constraints independent of the scenario menu."""
from itertools import product

import numpy as np
from scipy.optimize import linprog

from core import BASE, DEMAND_A, Q, REG, RESOURCE, R, TOTAL, counts, csv_write, frozen


def finite_bound(scenes, physics, initial):
    # Integrated nodal energy balance
    # C (x_end-x_start) + K integral(x) >= t BASE + Q total_jobs.
    # Drop nonnegative heat feedback and switching. Relax intermediate states and
    # mean temperatures to independent intervals, and accelerate fractional jobs.
    # Unconstrained passive nodes are also <= 80 C by the maximum principle.
    n = len(scenes)
    stride = 22
    a, b, eq, rhs = [], [], [], []
    capacity = np.diag(physics.net.c)
    for s, (rate, duration) in enumerate(scenes):
        cols = s*stride
        resources = np.zeros((4,n*stride))
        resources[:,cols:cols+6] = RESOURCE
        a.extend(resources)
        b.extend([duration]*4)
        heat = np.zeros((8,n*stride))
        heat[:,cols:cols+6] = Q
        heat[:,cols+6:cols+14] = -physics.net.k * duration
        heat[:,cols+14:cols+22] = -capacity
        if s:
            heat[:,cols-8:cols] = capacity
        a.extend(heat)
        b.extend(-duration*BASE if s else -duration*BASE-capacity@initial)
        jobs = np.zeros((2,n*stride))
        jobs[:,cols:cols+6] = np.stack([DEMAND_A,TOTAL])
        a_count,_ = counts(rate,REG["scenario_mix_pct"])
        eq.extend(jobs)
        rhs.extend([a_count*duration, rate*duration])
    bound = [(0,None)]*6 + [(0,45)]*16
    result = linprog(np.zeros(n*stride),A_ub=a,b_ub=b,A_eq=eq,b_eq=rhs,bounds=bound*n,
                     method="highs")
    if result.status not in (0,2):
        raise RuntimeError(result.message)
    return "relaxation_feasible" if result.success else "necessary_infeasible"


if __name__=="__main__":
    physics, histories, _ = frozen()
    rows = []
    for rate,m,order in product(REG["scenario_high_rates"],physics,REG["orderings"]):
        scenes = [(REG["scenes"][s][0] or rate,REG["scenes"][s][1]) for s in order]
        history = histories[m]["H600L"]
        x = np.array(history["temperature_C"])-R.TEMP
        rows.append({"high_rps":rate,"model":m,"order":order,"through_scene":len(scenes),
                     "status":finite_bound(scenes,physics[m],x)})
    csv_write("finite_relaxation.csv",rows)

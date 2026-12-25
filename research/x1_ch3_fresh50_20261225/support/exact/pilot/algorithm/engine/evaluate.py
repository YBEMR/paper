import platform_x1 as x
from platform_x1 import *
from scipy.optimize import milp, Bounds, LinearConstraint

def average(q):
    if len(q)==14:
        import four
        return four.average(q)
    return x.average(q)

def ordered(menus, plant, ini, seconds, reference=False, beam=None):
    """Rank exact pairs or bounded prefixes by the same average-power propagation."""
    states = [(0., (), np.r_[ini, 1., 0.])]
    for n, choices in enumerate(menus):
        candidates = []
        for i, recipe in enumerate(choices):
            p, b = x.average(recipe)
            matrix = plant.mat("average", tuple(p), tuple(b), seconds * 10000)[0]
            for _, prefix, state in states:
                end = matrix @ state
                score = state[9] + (sum(p) + .3) * seconds if reference else end[9]
                if reference:
                    end[9] = score
                candidates.append((round(float(score), 10), prefix + (i,), end))
        candidates.sort(key=lambda item: (item[0], item[1]))
        states = candidates[:beam] if beam and n < len(menus)-1 else candidates
    return [(score, *idx) for score, idx, _ in states]


def rank_pairs(menus,plant,ini,seconds,arm):
    if np.any(plant.ambient):
        rows=ordered(menus,plant,ini,seconds)
        return rows,{"admissible_pairs":len(rows)}
    if not all(menus):return [],{}
    pieces=[]
    for m in menus:
        rows=[]
        for q in m:
            p,b=average(q)
            A=(-plant.K+np.diag(plant.beta*b))/plant.C[:,None]
            model=np.zeros((10,10))
            model[:8,:8]=A
            model[:8,8]=p/plant.C
            model[9,:8]=plant.beta*b
            model[9,8]=p.sum()+.3
            M=expm(model*seconds)
            physical=max(np.linalg.solve(plant.K,p)[px.obs])<=45+1e-9
            rows.append((M,(p.sum()+.3)*seconds,physical))
        pieces.append(rows)
    ranked=[]
    for i,(m1,e1,ok1) in enumerate(pieces[0]):
        prefix=m1@np.r_[ini,1.,0.]
        for j,(m2,e2,ok2) in enumerate(pieces[1]):
            end=m2@prefix
            if arm=="CAuWS-based" and not (ok1 and ok2):continue
            if arm=="Niknafs-based" and max(max(end[px.obs]),max(prefix[px.obs]))>45:continue
            energy=e1+e2 if arm in ("CAuWS-based","Reference") else end[9]
            ranked.append((round(float(energy),10),i,j))
    ranked.sort()
    meta={"admissible_pairs":len(ranked)}
    if ranked and arm=="CAuWS-based":
        # With separate steady-cap bounds the two-group binary MILP is
        # separable. Sorted feasible pairs give every no-good-cut successor.
        c=np.array([x[1] for group in pieces for x in group])
        upper=np.array([x[2] for group in pieces for x in group],float)
        A=np.zeros((2,len(c)))
        A[0,:len(menus[0])]=1
        A[1,len(menus[0]):]=1
        sol=milp(c,integrality=np.ones(len(c)),bounds=Bounds(np.zeros(len(c)),upper),
                 constraints=LinearConstraint(A,[1,1],[1,1]),options={"mip_rel_gap":0.})
        assert sol.success and abs(sol.fun-ranked[0][0])<1e-7
        meta["milp_objective"]=float(sol.fun)
    return ranked,meta

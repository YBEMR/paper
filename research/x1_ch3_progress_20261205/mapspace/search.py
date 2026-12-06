"""K-best products of per-scene device assignments, independent of clock multiplicity."""
import heapq
import math
from itertools import zip_longest
from time import perf_counter

import numpy as np
from scipy.linalg import expm
from mapping_diversity import policy


def products(groups, weights):
    """Yield ordered tuples of local-map indices for an additive entry-state surrogate."""
    if not groups or any(not group for group in groups):
        return
    def cost(indices):
        return sum(w*group[i][0] for w,group,i in zip(weights,groups,indices))
    start=(0,)*len(groups)
    heap=[(cost(start),start)]
    seen={start}
    while heap:
        _,path=heapq.heappop(heap)
        yield path
        for d,group in enumerate(groups):
            if path[d]+1>=len(group):continue
            child=path[:d]+(path[d]+1,)+path[d+1:]
            if child not in seen:
                seen.add(child)
                heapq.heappush(heap,(cost(child),child))


def matrix(plant,p,b,seconds):
    A=np.zeros((10,10))
    A[:8,:8]=(-plant.K+np.diag(plant.beta*b))/plant.C[:,None]
    A[:8,8]=(p+plant.ambient)/plant.C
    A[9,:8]=plant.beta*b
    A[9,8]=sum(p)+.3
    return expm(A*seconds)


class MapSearch:
    first_window=False
    max_checks=1536
    potential=staticmethod(policy.potential)

    def __init__(self,rule,*,linked=None,spread=None):
        if rule not in ("MapEnergy","MapPotential","MapSpread","MapShared"):
            raise ValueError(rule)
        self.rule=rule
        self.linked=(rule=="MapShared") if linked is None else linked
        self.spread=(rule in ("MapShared","MapSpread")) if spread is None else spread

    def pool_capacity(self,seed_limit):
        return 128

    def map_candidates(self, menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        import evaluate
        import platform_x1 as x
        start=np.r_[ini,1.,0.]
        matrices={};layers=[];labels=[];class_ids={};counts=[]
        for menu,stage in zip(menus,modes):
            grouped={}
            for i,q in enumerate(menu):
                if q not in matrices:
                    p,b=evaluate.average(q)
                    matrices[q]=matrix(plant,p,b,case["scene_s"])
                score=float((matrices[q]@start)[9])
                bits=policy.signature(stage[q])
                candidate=(score,i,bits)
                if bits not in grouped or candidate<grouped[bits]:
                    grouped[bits]=candidate
            group=sorted(grouped.values())
            layers.append(group)
            # Repeated scene locking is allowed only when physical recipes and
            # the exact request-ordered mappings agree.
            identity=tuple((menu[i],bits) for _,i,bits in group)
            labels.append(class_ids.setdefault(identity,len(class_ids)))
            counts.append(len(group))
        free=products(layers,[1]*len(layers))
        linked=self.linked and len(class_ids)<len(labels)
        if linked:
            group_layers=[layers[labels.index(t)] for t in range(len(class_ids))]
            tied=products(group_layers,[labels.count(t) for t in range(len(class_ids))])
            expanded=(tuple(path[t] for t in labels) for path in tied)
            paths=(p for pair in zip_longest(free,expanded) for p in pair if p is not None)
        else:paths=free
        pool=[];seen=set();attempts=0;enumerated=0;clock=perf_counter()
        thermal=plant.beta*np.repeat(ini[1:3],[8,4])
        for path in paths:
            if perf_counter()>=deadline or attempts>=self.max_checks or len(pool)>=self.pool_capacity(limit):break
            enumerated+=1
            if path in seen:continue
            seen.add(path)
            indices=tuple(group[t][1] for group,t in zip(layers,path))
            recipes=[menu[t] for menu,t in zip(menus,indices)]
            mode=np.concatenate([stage[q] for stage,q in zip(modes,recipes)])
            attempts+=1
            plan,ok=x.cm.replay(j,mode,H,entry)
            if not ok:continue
            if self.first_window:
                pool.append(dict(path=indices,plan=plan,score=0.))
                continue
            z=start
            for q in recipes:z=matrices[q]@z
            score=float(z[9])
            credit=0. if self.rule=="MapEnergy" else policy.potential(j,plan,case["scene_s"]*10000,len(layers),thermal,x.px)
            pool.append(dict(path=indices,bits=policy.signature(mode),plan=plan,score=score,forecast=score-credit))
        chosen=self.select_pool(pool,limit)
        meta=dict(policy=self.rule,local_recipes=list(map(len,menus)),local_maps=counts,
                  frequency_product=math.prod(map(len,menus)),mapping_product=math.prod(counts),
                  linked=linked,enumerated=enumerated,screen_attempts=attempts,screened=len(pool),
                  screened_maps=len(pool),selection_s=perf_counter()-clock)
        return chosen,meta

    def select_pool(self,pool,limit):
        by_energy=sorted(pool,key=lambda v:(v["score"],v["path"]))
        if self.rule=="MapEnergy":
            chosen=by_energy[:limit]
        else:
            chosen=by_energy[:min(4,limit)]
            anchors={v["path"] for v in chosen}
            rest=sorted((v for v in pool if v["path"] not in anchors),key=lambda v:(v["forecast"],v["score"],v["path"]))
            while rest and len(chosen)<limit:
                i=0
                if self.spread:
                    cutoff=rest[0]["forecast"]+.001*abs(rest[0]["forecast"])
                    near=(i for i,v in enumerate(rest) if v["forecast"]<=cutoff)
                    i=max(near,key=lambda pos:min((rest[pos]["bits"]^k["bits"]).bit_count() for k in chosen))
                chosen.append(rest.pop(i))
        assert len({v["bits"] for v in chosen})==len(chosen)
        return chosen

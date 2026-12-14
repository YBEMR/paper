"""No priority queues, no backward or forward bounds. Truncate by cumulative score per layer."""
from mapspace import search as maps
K=384
def products_by_layer(groups,weights):
 if not groups or any(not g for g in groups):return
 # Independent additive scores. A partial sum is independent of all future choices.
 counts_used['mapping_lists']+=1
 rank=[(0.,())]
 def score(p):return sum(w*g[k][0] for w,g,k in zip(weights,groups,p))
 for g in groups:
  paths=(p+(k,) for _,p in rank for k in range(len(g)))
  rank=sorted((score(p),p) for p in paths)[:K]
 yield from (p for _,p in rank)
def thermal_by_layer(r,deadline,observed=None):
 # A heuristic for thermally coupled paths. There is no claim of exact top-K.
 counts_used['thermal_lists']+=1
 if not r.size:return
 assert not r.thermal_cap
 rank=[(0.,(),r.initial)]
 for mat,idx in r.blocks:
  if pc()>deadline:raise TimeoutError()
  candidates=[(round(float(s[9]),10),p+(j,),s) for _,p,z in rank for j,s in zip(idx,mat@z)]
  rank=sorted(candidates,key=lambda q:q[:2])[:K]
  if observed is not None:observed.append((len(candidates),len(rank)))
 for val,p,_ in rank:yield (val,*p)
def use_lists(apply):
 apply(maps,'products',products_by_layer)
 apply(RankedPaths,'__init__',short_init)
 apply(RankedPaths,'iter_until',thermal_by_layer)

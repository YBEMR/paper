"""Build the variants for one scene. No feedback from the search or thermal oracle."""
from functools import lru_cache
import numpy as np
import local as l
from local import formal,four,x,px,CAPS,PHASES
from synthesis.routing import PROFILE
ARMS=('Base','Exact','ThreeCap','OneCap','EnergyOnly','OneEach','ThreeTwo','ZeroPhase','Sync','Dedup','OneRecipe','Simple')
assert CAPS==(8500,9000,9500,9800,10000)
@lru_cache(None)
def build(count,dl,tail,el):
    K=len(count);ctx=l.context(count,dl,tail)
    caps=tuple(PROFILE['capacities_ticks'])
    old=formal.menu(count,dl,tail,True,el,True,caps) if K==2 else four.menu(count,dl,tail,el,True,caps)
    result={a:[] for a in ARMS[1:]}
    stats={a:dict(pairs=0,quotas=0,trials=0,legal=0,kept=0) for a in result}
    total=visits=pref=0
    for g,d in l.PAIRS:
        box=x.deadline_box(ctx[0],g,d,px.dur)
        if box is None:continue
        data=l.buckets(count,g,d,*box[:2],3,2)
        total+=int(sum(data[2]));visits+=int(sum(np.cumsum(data[2])));pref+=int(data[3])
        orig=sorted(x.quotas(count,g,d,True,box[:2],caps)) if K==2 else four.integer_pool(count,g,d,box[:2],caps)
        tested={}
        for a in result:
            rc=CAPS[::2] if a=='ThreeCap' else CAPS[-1:] if a in ('OneCap','Simple') else CAPS
            re,rl=(3,2) if a=='ThreeTwo' or (K==2 and a not in ('OneEach','Simple')) else (1,1)
            if a=='EnergyOnly':rl=0
            phases=PHASES[:1] if a=='ZeroPhase' else PHASES[:2] if a in ('Sync','Simple') else PHASES
            pool=l.selected(data,re,rl,rc)
            if a=='Exact':assert pool==orig,(count,g,d,pool,orig)
            legal=[]
            for q in pool:
                for ph in phases:
                    c=l.recipe(q,count,g,d,ph)
                    if c not in tested:
                        assert np.array_equal(l.modes(ctx[0],ctx[2],c),(x.assignment if K==2 else four.assignment)(ctx[0],ctx[2],c))
                        tested[c]=l.replay(c,ctx,box[2])
                    if tested[c] is not None:legal.append(tested[c])
            chosen=l.retain(legal,K==4 or a=='Dedup',1 if a=='OneRecipe' else 3)
            result[a].extend(chosen)
            v=stats[a];v['pairs']+=1;v['quotas']+=len(pool);v['trials']+=len(pool)*len(phases)
            v['legal']+=len(legal);v['kept']+=len(chosen)
    m={a:tuple(sorted(items)) for a,items in result.items()}
    assert m['Exact']==old,(count,dl,tail,el)
    m['Base']=old;stats['Base']=stats['Exact']
    return m,dict(count=count,dl=dl,tail=tail,electrical=el,K=K,prefixes=pref,valid=total,visits=visits,arms=stats)

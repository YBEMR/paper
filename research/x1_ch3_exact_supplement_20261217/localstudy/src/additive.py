"""D with a scalar score for each recipe. The physical model and all complete-plan checks are unchanged."""
from time import perf_counter
import numpy as np
import policy, evaluate, maps, platform_x1 as x
from synthesis.routing import PROFILE

def reference_credit(j, plan, scene_ticks, segments, thermal, px):
    return policy.potential(j,plan,scene_ticks,segments,np.zeros_like(thermal),px)

def local_reference(q, mode, case):
    """The upstream menu drops its score, so reconstruct the same one-second value here."""
    import formal, platform_four
    n=(len(q)-2)//3
    count=q[-n:]
    build=formal.workload if n==2 else platform_four.workload
    j,H=build([count],1,case['deadline_ms']*10,case['tail_ms']*10)
    entry=np.array([0,8])
    p,ok=x.cm.replay(j,mode[:len(j)],H,entry)
    assert ok
    return round(x.ref_fast(j,p,H,entry),10)

def unit_score(rule,q,mode,case,plant,ini):
    seconds=case['scene_s']
    if rule=='R':
        return local_reference(q,mode,case)*seconds
    if rule=='H':
        # Idle energy of both accelerators plus the reference activity energies for one second.
        # Time-only and CPU terms are common to all configurations of a given scene.
        px=x.px
        n=(len(q)-2)//3
        g,d=q[:2]
        count=np.asarray(q[-n:])
        dla=np.asarray(q[2:2+n])
        return float(seconds*(px.idle[g]+px.idle[d]+(count-dla)@px.inc[:,g]+dla@px.inc[:,d]))
    p,b=evaluate.average(q)
    if rule=='G':
        return float(seconds*(sum(p)+.3+plant.beta*(b@ini)))
    if rule=='Fsum':
        # Equivalent to the fixed-inlet diagnostic. Use the energy row once, no state per prefix.
        M=maps.matrix(plant,p,b,seconds)
        return float(M[9,8]+M[9,:8]@ini)
    raise ValueError(rule)

def diverse_top(rows, width):
    """Rows sorted by (rounded energy, index path). Prefer distinct assignments, then fill."""
    rows.sort(key=lambda row:row[:2])
    used=set();first=[];other=[]
    for row in rows:
        sig=row[3]
        if sig not in used:
            used.add(sig);first.append(row)
            if len(first)==width:return first
        elif len(other)<width:
            other.append(row)
    return sorted(first+other[:width-len(first)],key=lambda row:row[:2])

class Additive:
    potential=staticmethod(reference_credit)
    def __init__(self,rule):
        self.rule=rule
    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        width=PROFILE['max_checks']
        # Sort on rounded values only. Carry full precision when extending a prefix.
        beam=[(0.,(),0.,())]
        local={};sizes=[];expanded=[];scoring=0.;extending=0.
        for menu,stage in zip(menus,modes):
            if not menu:
                return [],dict(screen_attempts=0,screened=0,layer_sizes=sizes)
            t=perf_counter()
            layer=[]
            for idx,q in enumerate(menu):
                if q not in local:
                    local[q]=unit_score(self.rule,q,stage[q],case,plant,ini)
                layer.append((idx,local[q],policy.signature(stage[q])))
            sizes.append(len(layer))
            scoring+=perf_counter()-t;t=perf_counter()
            children=[]
            for _,path,cost,sig in beam:
                for idx,value,assignment in layer:
                    v=cost+value
                    children.append((round(v,10),path+(idx,),v,sig+(assignment,)))
            expanded.append(len(children))
            beam=diverse_top(children,width)
            extending+=perf_counter()-t
            if perf_counter()>=deadline:raise TimeoutError('candidate time limit')
        paths=((score,*path) for score,path,_,_ in beam)
        pool,attempts=policy.screen(paths,menus,modes,j,H,entry,x.cm.replay,deadline,max_checks=width)
        keep=policy.choose(pool,'unique',limit)
        return keep,dict(screen_attempts=attempts,screened=len(pool),layer_sizes=sizes,expanded=expanded,
                         unique_scores=len(local),score_s=scoring,extend_s=extending,
                         screened_maps=len({a['bits'] for a in pool}))

"""Version-checked alternatives at the Exact+ interfaces."""
import hashlib,inspect,types
from functools import lru_cache
from pathlib import Path
from time import perf_counter
import numpy as np
import standalone as st, additive, policy, candidate as b, exact_plus as xp
local=st.local
cm=st.x.cm
px=st.x.px

def prefix_menu(n,dl,tail):
    j,H,ix,entry=local.context(n,dl,tail)
    choices=[]
    # Reuse the identical two-label recurrence for every pair. Its two device
    # columns are numbered 7 and 11. Remap both the durations and initial switch.
    dur=px.dur.copy()
    for g,d in local.PAIRS:
        dur[:,7]=px.dur[:,g];dur[:,11]=px.dur[:,d]
        switches=np.array([7 if g==entry[0]else 0,11 if d==entry[1]else 8])
        paths,_,_=b.prefixes(j,dur,switches)
        for z,path in enumerate(paths):
            u=np.where(path==7,g,d)
            p,ok=cm.replay(j,u,H,entry)
            if not ok:continue
            # Counts are only metadata for the old interface, never a search coordinate.
            count=np.bincount(j[u==d,1],minlength=len(n))
            q=(g,d,*count,-1-z,*([0]*(len(n)-1)),*n)
            b.explicit[q]=u
            if cfg.front=='R':scores[q]=round(st.x.ref_fast(j,p,H,entry),10)
            choices.append(q)
    b.menus[n]=len(choices)
    return tuple(sorted(choices))

def simple_quota(n,dl,tail):
    ctx=local.context(n,dl,tail)
    result=[]
    for g,d in local.PAIRS:
        box=st.x.deadline_box(ctx[0],g,d,px.dur)
        if box is None:continue
        # One global energy minimum and one minimum peak occupancy. Reuse the
        # registered scan, aggregating all buckets before taking the minimum.
        pool=local.selected(local.buckets(n,g,d,*box[:2],1,1),1,1,(10000,))
        legal=[]
        for q in pool:
            for phase in local.PHASES:
                z=local.replay(local.recipe(q,n,g,d,phase),ctx,box[2])
                if z is not None:legal.append(z)
        result.extend(local.retain(legal,True,3))
    return tuple(sorted(result))

generate=types.FunctionType(b.generate.__code__,dict(b.generate.__globals__,build_menu=simple_quota))
def quota_menu(n,dl,tail):
    z=generate(n,dl,tail,b.explicit,b.log)
    b.menus[n]=len(z)
    return z
replay0=local.replay
def collect(*args):
    z=replay0(*args)
    if z is not None:scores[z[1]]=z[0]
    return z

def cost(q,u,case,plant,ini):
    if cfg.front=='R':
        if q not in scores:
            assert q in b.explicit
            scores[q]=additive.local_reference(q,u,case)
        return scores[q]*case['scene_s']
    return additive.unit_score('G',q,u,case,plant,ini if cfg.front=='G'else np.zeros_like(ini))

def truncate(beam,layer,diverse):
    children=[]
    for _,path,total,sig in beam:
        for i,v,a in layer:
            r=total+v
            children.append((round(r,10),path+(i,),r,sig+(a,) if diverse else ()))
    if diverse:return additive.diverse_top(children,384)
    children.sort(key=lambda x:x[:2])
    return children[:384]

class Select(st.TablePolicy):
    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        if not cfg.independent and cfg.select!='First':
            return super().map_candidates(menus,modes,j,H,entry,plant,
                ini if cfg.front=='G'else np.zeros_like(ini),case,limit,deadline)
        sizes=[];beam=[(0.,(),0.,())];values={}
        for menu,m in zip(menus,modes):
            if not menu:return [],dict(screen_attempts=0,screened=0,layer_sizes=sizes)
            sizes.append(len(menu))
            stage=[]
            for i,q in enumerate(menu):
                if q not in values:values[q]=cost(q,m[q],case,plant,ini)
                stage.append((i,values[q],policy.signature(m[q]) if cfg.diverse else None))
            if cfg.independent:
                i,v,_=min(stage,key=lambda z:(round(z[1],10),z[0]))
                _,path,total,_=beam[0];beam=[(total+v,path+(i,),total+v,())]
            else:beam=truncate(beam,stage,cfg.diverse)
            assert perf_counter()<deadline
        keep=[];tried=set();used=set();checks=0
        for value,path,_,_ in beam:
            checks+=1
            u=np.concatenate([m[menu[i]] for i,menu,m in zip(path,menus,modes)])
            sig=policy.signature(u)
            if sig in used or u.tobytes() in tried:continue
            tried.add(u.tobytes())
            p,ok=cm.replay(j,u,H,entry)
            if ok:
                keep.append(dict(path=path,score=value,bits=sig,plan=p))
                used.add(sig)
                if len(keep)==cfg.width or cfg.independent:break
        self.config={id(z['plan']):tuple(m[i]for m,i in zip(menus,z['path']))for z in keep}
        self.tab=None
        return keep,dict(screen_attempts=checks,screened=len(keep),layer_sizes=sizes)
def choose(*args):
    _,meta=st.select(*args)
    return Select(),meta
def retime(*args):return st.compact(*args,rule=cfg.dp)

# Only edit nomination and the frozen-trajectory setup. Reuse the same physics, admission,
# complete-sequence replay and winner selection. ExactPlus always uses the unedited function.
original=st.original
assert hashlib.sha256(Path(st.formal.__file__).read_bytes()).hexdigest()=='ddb369e2f8b1eacd37363d376def8c4da1f931b16b30057af509182c225213de'
@lru_cache(None)
def engine(rule,dp):
    if rule=='Table':return original
    s=inspect.getsource(original)
    def replace(start,end,new):
        nonlocal s
        i=s.index(start);s=s[:i]+new+s[s.index(end,i):]
    if rule=='J':
        replace('            if diversify and search_rule!="NoPotential"', '            ordered=sorted(safe','')
    elif rule in ('First','None'):
        replace('            metric="reference_J"', '            nomination_time=time.',
                '            ordered='+('list(seen)'if rule=='First'else '[]')+'\n')
    if dp in ('Ref','Init'):
        replace('                    p=rec["plans"][key];L=', '                    z=x.retime',
                '                    p=rec["plans"][key];L=None;tr=ini[None,:]*plant.beta\n')
    ns=original.__globals__.copy()
    exec(compile(s,'<D285 adapted solve_case>','exec'),ns)
    return ns['solve_case']
def enable(c):
    global cfg,scores,run
    cfg=c;scores={}
    xp.enable('ExactPlus')
    local.replay=collect if cfg.front=='R'else replay0
    if c.menu=='Quota':local.exact_menu=quota_menu
    if c.menu=='Prefix':local.exact_menu=prefix_menu
    run=engine(c.select,c.dp)
    st.routing.select=st.select if c.select=='Table' and c.front=='G' and not c.independent else choose
    st.x.retime=st.compact if c.dp=='Exact' else retime

"""Three bounded changes to local.exact_menu, Additive and TablePolicy.
Loaded after the official standalone worker chose its engine and package paths.
"""
from time import perf_counter
import standalone as st
from standalone import x, np, local
import additive, policy, priority
from numba import njit


@njit
def upper(j, dur):
    # Equal processing times within each class and frequency. Releases and deadlines
    # agree. The greedy subsequence finishes each accepted job as early as possible.
    free=np.zeros_like(dur)
    taken=np.zeros_like(dur)
    for i in range(len(j)):
        k=j[i,1]
        for f in range(12):
            end=max(free[k,f],j[i,4])+dur[k,f]
            if end+2<=j[i,2]:
                free[k,f]=end
                taken[k,f]+=1
    return taken


def tightened(count, dl, tail):
    ctx=local.context(count,dl,tail)
    j=ctx[0]
    u=upper(j,x.px.dur)
    n=np.array(count)
    K=len(count)
    re,rl=(3,2) if K==2 else (1,1)
    out=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(j,g,d,x.px.dur)
        if box is None:continue
        lo=np.maximum(box[0],n-u[:,g])
        hi=np.minimum(box[1],u[:,d])
        if np.any(lo>hi):continue
        bins=local.buckets(count,g,d,lo,hi,re,rl)
        pool=local.selected(bins,re,rl,local.CAPS)
        cand=(local.recipe(q,count,g,d,p) for q in pool for p in local.PHASES)
        valid=[v for v in (local.replay(c,ctx,box[2]) for c in cand) if v is not None]
        out.extend(local.retain(valid,K==4,3))
    return tuple(sorted(out))


@njit
def summary(j,mode,dur):
    # Per device: total work, earliest finish ignoring input, latest allowable
    # input after a possible switch, frequency. Times remain absolute.
    z=np.zeros((2,4),np.int64)
    z[:,2]=1<<55
    z[:,3]=-1
    for i in range(len(j)):
        f=mode[i]
        u=int(f>=8)
        assert z[u,3] in (-1,f)
        t=dur[j[i,1],f]
        z[u,0]+=t
        z[u,1]=max(z[u,1],j[i,4])+t
        z[u,2]=min(z[u,2],j[i,2]-2-z[u,0])
        z[u,3]=f
        if z[u,1]+2>j[i,2]:z[u,2]=-1
    return z


@njit
def extend(before,options):
    # A scene without jobs on a device neither resets its clock nor forces a switch.
    n,m=len(before),len(options)
    out=np.empty((n*m,4),np.int64)
    for i in range(n):
        for a in range(m):
            b=i*m+a
            for u in range(2):
                total,floor,latest,f=options[a,u]
                end,clock=before[i,u],before[i,u+2]
                if f==-1:
                    out[b,u]=end
                    out[b,u+2]=clock
                else:
                    start=end+5*(clock!=f)
                    if start>latest:
                        out[b,0]=-1
                        break
                    out[b,u]=max(floor,start+total)
                    out[b,u+2]=f
    return out


@njit
def thermal_gains(j,p,sc,load,tt,tr,beta,dur,inc,slope):
    # Integrate the interpolated rise at event boundaries already certified.
    integral=np.zeros((2,len(tt)))
    for u in range(2):
        for h in range(1,len(tt)):
            integral[u,h]=integral[u,h-1]+0.5*(tt[h]-tt[h-1])*(tr[h-1,u+1]+tr[h,u+1])
    out=np.zeros(len(j))
    for i in range(len(j)):
        f,s,e=p[i]
        u=int(f>=8)
        k=j[i,1]
        a,b=np.searchsorted(tt,s),np.searchsorted(tt,e)
        assert tt[a]==s and tt[b]==e
        theta=beta*(integral[u,b]-integral[u,a])/(e-s)
        room=(j[i,2]-e-2)*(1.-load[sc[i],u])
        w=int(np.floor((e-s)+room+1e-9))
        current=inc[k,f]+theta*slope[k,f]
        for g in range(0 if u==0 else 8,8 if u==0 else 12):
            ch=g!=f
            if dur[k,g]+5*ch<=w:
                out[i]=max(out[i],current-(inc[k,g]+theta*slope[k,g]+.000375*ch))
    return out


class Boundary(st.TablePolicy):
    def __init__(self,traces=None,test=False):
        super().__init__()
        self.traces=traces
        self.test=test

    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        width=additive.PROFILE['max_checks']
        beam=[(0.,(),0.,(),0)]
        before=np.array([[0,0,*entry]],dtype=np.int64)
        cost_cache={}
        sizes=[];expanded=[];cut=[]
        scoring=extending=0.
        start=0
        self.beta=plant.beta
        for menu,stage in zip(menus,modes):
            if not menu:
                return [],dict(screen_attempts=0,screened=0,layer_sizes=sizes,expanded=expanded,cut=cut)
            t=perf_counter()
            layer=[];summaries=[]
            end=start+len(stage[menu[0]])
            part=j[start:end]
            for idx,q in enumerate(menu):
                if q not in cost_cache:
                    cost_cache[q]=additive.unit_score(self.rule,q,stage[q],case,plant,ini)
                layer.append((idx,cost_cache[q],policy.signature(stage[q])))
                summaries.append(summary(part,stage[q],x.px.dur))
            start=end
            sizes.append(len(layer))
            scoring+=perf_counter()-t
            t=perf_counter()
            states=extend(before,np.asarray(summaries))
            ok=(states[:,0]>=0).tolist()
            children=[]
            b=0
            for _,path,cost,sig,_ in beam:
                for idx,value,assignment in layer:
                    if ok[b]:
                        v=cost+value
                        children.append((round(v,10),path+(idx,),v,sig+(assignment,),b))
                    b+=1
            expanded.append(b)
            cut.append(b-len(children))
            beam=additive.diverse_top(children,width)
            if not beam:break
            before=states[[r[-1] for r in beam]]
            extending+=perf_counter()-t
            if perf_counter()>=deadline:raise TimeoutError('candidate time limit')
        paths=((score,*path) for score,path,_,_,_ in beam)
        pool,attempts=policy.screen(paths,menus,modes,j,H,entry,x.cm.replay,deadline,max_checks=width)
        keep=policy.choose(pool,'unique',limit)
        self.config={id(z['plan']):tuple(m[i] for m,i in zip(menus,z['path'])) for z in keep}
        self.tab=None
        return keep,dict(screen_attempts=attempts,screened=len(pool),layer_sizes=sizes,expanded=expanded,
                         cut=cut,unique_scores=len(cost_cache),score_s=scoring,extend_s=extending,
                         screened_maps=len({a['bits'] for a in pool}))

    def potential(self,j,plan,scene_ticks,segments,thermal,px):
        if self.traces is None:
            return super().potential(j,plan,scene_ticks,segments,thermal,px)
        if self.tab is None:
            self.tab=(px.bs-px.ib)*px.dur/10000.
            self.sc=j[:,0]//scene_ticks
            self.load={}
        idx=self.config[id(plan)]
        for q in idx:
            if q not in self.load:self.load[q]=priority.workload(q,px)
        ratios=np.array([self.load[q] for q in idx])/10000.
        tt,tr=self.traces[id(plan)]
        def estimate(beta):
            return float(thermal_gains(j,plan,self.sc,ratios,tt,tr,beta,px.dur,px.inc,self.tab).sum())
        if self.test:
            old=priority.score_table(j,plan,self.sc,ratios,priority.benefit(px))
            assert abs(estimate(0.)-old)<1e-12
        return estimate(self.beta)

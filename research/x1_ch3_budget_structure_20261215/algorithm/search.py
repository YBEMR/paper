"""Single-case experiment. Candidate menus and ledger are the pinned Core routines."""
from pathlib import Path
import sys,time,heapq,math,itertools,os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common_io import *
fixed()
start(CORE/'algorithm/engine')
import entry as base, numpy as np, policy, maps, evaluate, four, formal, platform_x1 as x
from scipy.linalg import expm
from time import perf_counter as clock
from collections import defaultdict,Counter
from platform_x1 import px
from synthesis.routing import repeated_mix

def cfg(name,kind='C0',checks=384,pool=128,seeds=20,picks=4,nom='potential',keep=1,linked=None,cover=False):
    return dict(name=name,kind=kind,checks=checks,pool=pool,seeds=seeds,picks=picks,nom=nom,keep=keep,linked=linked,cover=cover,cert_cap=seeds+picks)

def setup(c):
    if len(c['counts'][0])==2:return formal.setup(c)
    ref,cl,ini,h=x.plant_entry(c)
    if c['history_period'] is None:
        cl=np.array(x.cm.old['pair']);ini=ref.idle(cl)
        h=dict(safe=bool(35+max(ini[px.obs])<80),entry_peak=float(35+max(ini[px.obs])),duration_s=0)
    plant=four.activate(c['profile'])
    x.cm.matrices=px.matrices=plant.mat
    j,H=four.workload(c['counts'],c['scene_s'],10*c['deadline_ms'],10*c['tail_ms'])
    return plant,cl,ini,h,j,H

def menus(c,j):
    """Time only the integer pools inside the local configuration builder."""
    n=list(map(tuple,c["counts"]));dim=len(n[0])
    width=c['scene_s']*10000
    chunks=np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(n))))
    index,assign=(x.release_index,x.assignment) if dim==2 else (four.indices,four.assignment)
    coords=[index(a) for a in chunks]
    owner,attr=(x,'quotas') if dim==2 else (four,'integer_pool')
    original=getattr(owner,attr);cost=0.
    def timed(*a,**k):
        nonlocal cost
        t=clock();v=original(*a,**k);cost+=clock()-t;return v
    setattr(owner,attr,timed)
    try:
        flags=dict(deadline_bounds=True,capacities=tuple(base.PROFILE['capacities_ticks']))
        el=c['plant'].split('-')[-1];dl=10*c['deadline_ms'];tail=10*c['tail_ms']
        ms=[formal.menu(z,dl,tail,True,el,**flags) if dim==2 else four.menu(z,dl,tail,el,**flags) for z in n]
    finally:setattr(owner,attr,original)
    modes=[{q:assign(a,ix,q) for q in layer} for layer,a,ix in zip(ms,chunks,coords)]
    if len(ms)>2:
        for i,l in enumerate(ms):
            seen={}
            for q in l:seen.setdefault((q[:2+dim],modes[i][q].tobytes()),q)
            ms[i]=tuple(seen.values())
    return ms,modes,cost

def thermal(obj,indices,meta,deadline):
    """Core's exact path keys; include ambient forcing for the two-scene check."""
    mats={};blocks=[];S=len(indices);plant=obj.plant;seconds=obj.c['scene_s']
    for l,ids in zip(obj.ms,indices):
        for i in ids:
            q=l[i]
            if q not in mats:
                p,b=evaluate.average(q)
                A=np.zeros((10,10))
                A[:8,:8]=(-plant.K+np.diag(plant.beta*b))/plant.C[:,None]
                A[:8,8]=(p+plant.ambient)/plant.C
                A[9,:8]=plant.beta*b;A[9,8]=p.sum()+.3
                # The invariant 1 cancels in differences, also below reference ambient.
                v=[0,1,2,3,4,5,6,7,9];B=A[np.ix_(v,v)]
                assert np.min(B-np.diag(np.diag(B)))>=0
                mats[q]=expm(A*seconds)
        blocks.append(np.asarray([mats[l[i]] for i in ids]))
    if any(len(a)==0 for a in indices):return
    heap=[(0.,(),obj.z)]
    while heap and clock()<deadline:
        score,path,z=heapq.heappop(heap)
        r=len(path)
        if r==S:
            yield 'thermal',score,path;continue
        prod=blocks[r]@z
        meta['children']+=len(prod)
        if r==S-1:meta['leaves']+=len(prod)
        for k,child in enumerate(prod):
            if r==S-1:cost=round(float(child[9]),10)
            else:
                low=child
                for block in blocks[r+1:]:low=(block@low).min(axis=0)
                cost=round(float(low[9])-1e-11*max(1.,abs(low[9])),10)
            heapq.heappush(heap,(cost,path+(indices[r][k],),child))
        meta['max_heap']=max(meta['max_heap'],len(heap))

def groups(o,keep):
    cache={};layers=[];labels=[];ids={}
    for menu,stage in zip(o.ms,o.modes):
        g=defaultdict(list)
        for i,q in enumerate(menu):
            if q not in cache:
                p,b=evaluate.average(q)
                cache[q]=float((maps.matrix(o.plant,p,b,o.c["scene_s"])@o.z)[9])
            bits=policy.signature(stage[q])
            g[bits].append((cache[q],i,bits))
        layer=sorted(rec for a in g.values() for rec in sorted(a)[:keep or None])
        layers.append(layer)
        identity=tuple((menu[i],bits) for _,i,bits in layer)
        labels.append(ids.setdefault(identity,len(ids)))
    return layers,labels

def additive(layers,labels,linked,meta):
    S=len(layers);D=len(set(labels));nf=nl=0
    free=maps.products(layers,[1]*S)
    linked=bool(linked and D<S)
    meta['linked_enabled']=linked
    if linked:
        tied=maps.products([layers[labels.index(i)] for i in range(D)],[labels.count(i) for i in range(D)])
        rows=itertools.zip_longest(free,(tuple(q[i] for i in labels) for q in tied))
    else:rows=((p,None) for p in free)
    for a,b in rows:
        meta['leaves']+=int(a is not None)+int(b is not None)
        for source,path in (('free',a),('linked',b)):
            if path is not None:
                yield source,sum(l[i][0] for l,i in zip(layers,path)),tuple(l[i][1] for l,i in zip(layers,path))

def signature(mode):return digest((mode>=8).tobytes())
def rank(o,v,meta,end):
    kind=v['kind'];mixed=repeated_mix(o.c['counts']);n=len(o.ms)
    additive_path=kind in ('G','C4','L') or (kind in ('C0','C1','U') and mixed)
    ids=[list(range(len(q))) for q in o.ms]
    if additive_path or kind=='C3':
        layers,labels=groups(o,v['keep'])
        meta['local_reps']=list(map(len,layers));meta['labels']=labels
        if additive_path:
            meta['route']='additive'
            linked=v['linked'] if v['linked'] is not None else kind not in ('C1','C4')
            return additive(layers,labels,linked,meta)
        ids=[sorted(i for _,i,_ in g) for g in layers]
    if n==2 and kind not in ('C2','C3','U'):
        ms=o.ms
        ranked,_=evaluate.rank_pairs(ms,o.plant,o.ini,o.c['scene_s'],'Proposed')
        meta.update(route='pair',leaves=len(ranked))
        return (('pair',a,tuple(p)) for a,*p in ranked)
    meta['route']='thermal'
    return thermal(o,ids,meta,end)

def screen(o,v,end):
    meta=dict(children=0,leaves=0,max_heap=0,linked_enabled=False)
    t=clock();it=rank(o,v,meta,end);direct=meta['route']=='additive'
    counts=Counter();trace=[];coord=set();freq=set();seenmap=set();legalmap=set();badmap=set()
    ordered=[];extra=[];origin={};replay_s=0.;poolcount=0
    # Duplicated coordinates consume stream positions but not checks in additive search.
    reason='exhausted'
    for source,score,path in it:
        if clock()>=end:reason='clock';break
        counts[source]+=1
        if direct and path in coord:
            counts['duplicate']+=1;trace.append([source,score,path,'dup',None,None,None]);continue
        coord.add(path)
        counts['checks']+=1
        mode=np.concatenate([d[m[i]] for d,m,i in zip(o.modes,o.ms,path)])
        fid=digest(mode.astype('<i8',copy=False).tobytes());mid=signature(mode)
        seenmap.add(mid);pid=None
        if fid in freq and not direct:
            flag='same_clock'
        else:
            freq.add(fid)
            tm=clock();plan,ok=x.cm.replay(o.j,mode,o.H,o.entry);replay_s+=clock()-tm
            counts['replays']+=1
            if not ok:badmap.add(mid);flag='failed'
            else:
                counts['legal']+=1;pid=x.schedule_hash(plan)
                first=mid not in legalmap
                if first and mid in badmap:counts['salvaged']+=1
                legalmap.add(mid)
                flag='first' if first else 'other'
                if first or not direct:
                    poolcount+=1
                    item=(pid,mid,plan,source,len(trace)+1)
                    if not v['cover'] or len(ordered)+len(extra)<v['pool']:
                        (ordered if first else extra).append(item)
                    elif first and len(ordered)<v['seeds']:
                        extra.pop()
                        ordered.append(item)
                    if v['cover']:assert len(ordered)+len(extra)<=v['pool']
        trace.append([source,score,path,flag,fid,mid,pid])
        if direct and len(ordered)>=v['seeds']:reason='seeds';break
        if not direct and poolcount>=v['pool'] and (not v['cover'] or len(ordered)>=v['seeds']):reason='pool';break
        if counts['checks']>=v['checks']:reason='checks';break
    # Core takes raw legal prefix when the entire pool fits, else first per map then fill.
    picked=(ordered+extra)
    if not direct and poolcount<=v['seeds']:picked.sort(key=lambda a:a[-1])
    picked=picked[:v['seeds']]
    # Coverage guard permits scanning past a saturated pool. Retain the first P
    # legal recipes except that a new mapping can evict the last duplicate.
    if v['cover'] and poolcount>v['pool']:assert v['pool']>=v['seeds']
    assert len({a[0] for a in picked})==len(picked)
    meta.update(visited=len(trace),checks=counts['checks'],unique_clocks=len(freq),replays=counts['replays'],legal=counts['legal'],maps=len(seenmap),legal_maps=len(legalmap),salvaged=counts['salvaged'],seed_maps=len({a[1] for a in picked}),dup=counts['duplicate'],linked_checked=counts['linked']-sum(r[0]=='linked' and r[3]=='dup' for r in trace),linked_seeds=sum(a[3]=='linked' for a in picked),stop=reason,stored=min(poolcount,v['pool']) if not direct else len(picked))
    return picked,meta,trace,clock()-t-replay_s,replay_s

class Study:
    def __init__(self,tag):
        self.tag=tag; self.c=cases()[tag]
        self.receipts={};self.refine={};self.pot={};self.plans={};self.traces={};self.runs={}
        self.begin=clock()
        c=self.c
        self.limit=x.cm.limit=float(c.get('limit_C',80))
        self.plant,self.entry,self.ini,h,self.j,self.H=setup(c)
        self.z=np.r_[self.ini,1.,0.]; self.history=h
        self.jobs=x.schedule_hash(self.j)
        self.r0=dict(setup_s=clock()-self.begin,lower_s=0.,quota_s=0.,menu_s=0.)
        self.status=None;self.proof={}
        if not h['safe'] or h['entry_peak']>self.limit+1e-8:
            self.status='invalid_history';return
        is4=self.j[:,1].max()>1
        t=clock()
        try:self.lower=(four.lower if is4 else formal.relax)(c,self.plant,self.entry,self.ini,self.H)
        except RuntimeError as e:
            if 'infeasible' not in str(e).lower():raise
            self.proof=base.witness(c,px.dur)
            if not self.proof:raise
            self.status='proven_infeasible';return
        self.r0['lower_s']=clock()-t
        self.start=clock()
        self.ms,self.modes,quota=menus(c,self.j)
        self.r0.update(quota_s=quota,menu_s=clock()-self.start-quota)
    def cert(self,p):
        j,H,entry=self.j,self.H,self.entry
        x.cm.validate(j,p,H,entry)
        L=x.cm.ledger(j,p,H,entry)
        assert abs(x.ref_fast(j,p,H,entry)-L[2])<1e-7
        v,tr=x.cm.evaluate(self.c['plant'],L,self.ini)
        if v['safe']:assert v['J']>=self.lower-1e-7 and v['upper']<=self.limit-1e-7 and not v['unc']
        return dict(v,reference_J=L[2],mapping=signature(p[:,0]),event_peak_C=35+float(tr[:,px.obs].max()),switches=L[3])
    def solve(self,v,cold=False):
        c=self.c;seedlim=v['seeds'];start=self.begin if not self.runs else clock()
        end=(self.start if not self.runs and not self.status else start)+600.
        stamps=dict(self.r0);stamps.update(combine_s=0.,replay_s=0.,initial_cert_s=0.,nomination_s=0.,trace_s=0.,dp_s=0.,final_cert_s=0.)
        early=self.status;seen={};first=None;ids=[];picks=[];out=[];prio={};recovery=False
        ncert=ndp=0
        meta=dict(route='early',stop=early);trace_id=None
        if early is None:
            seeds,meta,trace,combine,rep=screen(self,v,end)
            stamps.update(combine_s=combine,replay_s=rep)
            plants={}
            for pid,mid,p,source,n in seeds:
                if clock()>=end:break
                t=clock()
                if pid not in self.receipts:self.receipts[pid]=self.cert(p);ncert+=1
                if clock()>=end:break
                seen[pid]=self.receipts[pid]
                assert seen[pid]['mapping']==mid
                ids.append(pid);plants[pid]=p
                if first is None and seen[pid]['safe']:first=clock()-start
                stamps['initial_cert_s']+=clock()-t
            t=clock()
            safe=[k for k in ids if seen[k]['safe']]
            thermal=self.plant.beta*np.repeat(self.ini[1:3],[8,4])
            for pid in safe:
                if v['nom']=='potential' and pid not in self.pot:
                    self.pot[pid]=policy.potential(self.j,plants[pid],c['scene_s']*10000,len(self.ms),thermal,px)
                prio[pid]=seen[pid]['J']-(self.pot[pid] if v['nom']=='potential' else 0.)
            order=sorted(safe,key=lambda k:(prio[k],k))
            if not order and ids:
                recovery=True
                order=sorted(ids,key=lambda k:(seen[k]['peak'],seen[k]['J'],k))
            stamps['nomination_s']=clock()-t
            used=set()
            for pid in order:
                if len(used)>=v['picks'] or len(seen)>=v['cert_cap'] or clock()>=end:break
                mid=seen[pid]['mapping']
                if mid in used:continue
                used.add(mid);picks.append(pid)
                if pid not in self.refine:
                    t=clock();p=plants[pid];L=x.cm.ledger(self.j,p,self.H,self.entry)
                    recheck,tr=x.cm.evaluate(c['plant'],L,self.ini)
                    assert abs(recheck['J']-seen[pid]['J'])<1e-7
                    stamps['trace_s']+=clock()-t
                    t=clock()
                    z=x.retime(self.j,p,self.H,self.entry,L,tr*self.plant.beta)
                    stamps['dp_s']+=clock()-t
                    assert np.array_equal(p[:,0]>=8,z[:,0]>=8)
                    self.refine[pid]=z;ndp+=1
                t=clock();z=self.refine[pid];k=x.schedule_hash(z);plants[k]=z
                if k not in self.receipts:self.receipts[k]=self.cert(z);ncert+=1
                if clock()>=end:break
                seen[k]=self.receipts[k];out.append(k)
                if first is None and seen[k]['safe']:first=clock()-start
                stamps['final_cert_s']+=clock()-t
            assert len(seen)<=v['cert_cap'] and len(ids)<=seedlim and len(picks)<=v['picks']
        winner=min((k for k in seen if seen[k]['safe']),key=lambda k:(seen[k]['J'],k),default=None)
        initial=min((k for k in ids if seen[k]['safe']),key=lambda k:(seen[k]['J'],k),default=None)
        diag=self.proof
        if early is None and winner is None:diag=base.explain(self.j,px.dur)
        status=early or ('safe' if winner else ('proven_infeasible' if diag.get('status')=='proven_infeasible' else 'no_safe_schedule_found'))
        if winner:self.plans[winner]=plants[winner]
        total=clock()-start
        if clock()>=end:raise RuntimeError('600s exceeded, classify separately')
        if not early:
            trace_id=key(trace)
            self.traces[trace_id]=trace
        if cold:
            assert ndp==len(picks) and ncert==len(seen)
        run=dict(config=v,meta=meta,status=status,diagnosis=diag,winner=winner,initial=initial,seeds=ids,picks=picks,out=out,certs=len(seen),
                 first_safe_s=first,elapsed_s=total,times=stamps,trace=trace_id,priorities=prio,recovery=recovery,
                 timing='serial_cold' if cold else 'quality_cache_not_comparable',new_dp=ndp,new_cert=ncert)
        self.runs[v['name']]=run
        return run
    def archive(self):
        return dict(tag=self.tag,case=self.c,input_sha=key(self.c),jobs_hash=self.jobs,H=self.H,entry=self.entry,initial=self.ini,history=self.history,
            menus=getattr(self,'ms',None),runs=self.runs,certificates=self.receipts,plans=self.plans,trace=self.traces,platform=versions())
    def compare(self):
        orig=ROOT/'evidence/reference'/(self.tag+'.json.gz')
        if not orig.exists():return
        q=unbox(orig);p=q['delivery'];r=self.runs['C0'];s=p['search'] or {}
        assert (p['status'],p['winner'],p['jobs_hash'])==(r['status'],r['winner'],self.jobs),self.tag
        assert s.get('screen_attempts',0)==r['meta'].get('checks',0)
        assert [k['id'] for k in s.get('events',[]) if k['stage']=='construct']==r['seeds']
        assert s.get('seeds_for_joint',[])==r['picks'] and s.get('joint_results',[])==r['out']
        assert len(q['certificates'])==r['certs']
        for pid,u in q['certificates'].items():
            assert all(u[k]==self.receipts[pid][k] for k in ('J','peak','upper','safe','mapping','unc'))
        r['reference_equal']=True

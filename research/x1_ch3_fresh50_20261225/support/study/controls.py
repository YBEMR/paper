"""Research-only scoring policy plugged into the unmodified solver."""
from pathlib import Path
import sys
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1])]
from design import *
import engine as e, time, gzip,os,multiprocessing
from engine import x,cm,st,local,np,px,formal,pf
import four,priority,additive,certification
from numba import njit
st.routing.select=st.select
x.retime=st.compact
trialcache={}
def init(k):
    e.config(k)
def prepare4(c):
    assert c['history_period']==2600 and c['profile']=='central' and c['limit_C']==80
    plant,cl,ini,h=e.plant,e.cl,e.ini,e.history;plant.cache.clear()
    j,H=pf.workload(c['counts'],c['scene_s'],10*c['deadline_ms'],10*c['tail_ms'])
    return plant,cl,ini,h,j,H
@njit
def frozen(j,p,H,entry,base,inc):
    E=0.
    for u in range(2):
        prev=entry[u];t=0
        for i in range(len(j)):
            f,a,b=p[i]
            if (f>=8)!=u:continue
            E+=base[prev]*(a-t)+3.75*(prev!=f)+(base[f]+inc[j[i,1],f])*(b-a)
            t=b;prev=f
        E+=base[prev]*(H-t)
    return E/10000.
def local_trial(n,mode,c,entry,ini,plant,static):
    dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    key=(n,dl,tail,entry.tobytes(),ini.tobytes(),c['plant'],mode.tobytes(),static)
    if key in trialcache:return trialcache[key]
    j,H,ix,_=local.context(n,dl,tail)
    p,ok=cm.replay(j,mode,H,entry)
    if not ok:
        trialcache[key]=None
        return None
    if static:
        theta=plant.beta*ini
        off=np.repeat(theta[1:3],[8,4])
        base=px.idle+px.ib*off;inc=px.act+(px.bs-px.ib)*off
        z=st.compact(j,p,H,entry,None,theta[None,:],rule='Init')
        res=min(frozen(j,b,H,entry,base,inc) for b in [p,z]),None
    else:
        L=cm.ledger(j,p,H,entry)
        v,tr=certification.evaluate(c['plant'],L,ini,80.)
        z=st.compact(j,p,H,entry,L,tr*plant.beta)
        w,_=certification.evaluate(c['plant'],cm.ledger(j,z,H,entry),ini,80.)
        a=min((v,w),key=lambda v:v['J'])
        res=a['J'],a['peak']
    trialcache[key]=res
    return res
class Single:
    def __init__(self,arm):self.arm=arm
    @staticmethod
    def potential(*args):return 0.
    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        arm=self.arm;static=arm.startswith('F');hot=arm.startswith('H');allm=arm=='ALL'
        cap=0 if arm=='G' else (999 if allm else int(arm[1:]))
        m=np.empty(0,dtype=np.int64);path=[];checks=0;nt=0;nd=0;nf=0;meta=[];localcpu=0.
        reuse={}
        def info(ok):
            return dict(screened=int(ok),screen_attempts=checks,lt=nt,distinct=nd,fallback=nf,first=meta,local_cpu=localcpu)
        if not all(menus):return [],info(False)
        for n0,menu,stage in zip(case['counts'],menus,modes):
            n=tuple(n0)
            if n not in reuse:
                by=sorted(range(len(menu)),key=lambda i:(round(additive.unit_score('G',menu[i],stage[menu[i]],case,plant,ini),10),i))
                seen=set();trial=[];attempt=0
                if cap:
                    start=time.process_time()
                    for i in (range(len(menu)) if allm else by):
                        mode=stage[menu[i]][:sum(n)]
                        sig=mode.tobytes() if allm else (mode>=8).tobytes()
                        if sig in seen:continue
                        seen.add(sig)
                        score=local_trial(n,mode,case,entry,ini,plant,static)
                        if score is None:continue
                        nt+=1
                        trial.append((bool(hot and score[1]>case['limit_C']),score[0],i,score[1]))
                        if len(trial)>=cap:break
                    localcpu+=time.process_time()-start
                head=[v[2] for v in sorted(trial)]
                names=set(head);order=head+[i for i in by if i not in names]
                reuse[n]=order,head,trial;nd+=1
            order,head,trial=reuse[n]
            for i in order:
                if checks>=384:return [],info(False)
                checks+=1
                z=np.concatenate([m,stage[menu[i]]])
                plan,ok=cm.replay(j[:len(z)],z,H,entry)
                if ok:
                    m=z;path.append(i)
                    if cap and i not in head:nf+=1
                    meta.append([i,head,next(((v[1],v[3]) for v in trial if v[2]==i),None)])
                    break
            else:return [],info(False)
        return [dict(path=tuple(path),score=0.,plan=plan)],info(True)
def run(c,arm,clear=False):
    if clear:st.menu.cache_clear();trialcache.clear()
    def router(*a):
        _,meta=st.select(*a)
        return Single(arm),dict(meta,route=arm)
    st.routing.select=st.select if arm in ('J','NP') else router
    cm.limit=c['limit_C']
    opts=dict(prepare=prepare4,lower_bound=four.lower,index=pf.indices) if e.K==4 else {}
    if arm=='NP':opts['search_rule']='NoPotential'
    start=time.perf_counter();cpu=time.process_time()
    try:
        r=st.solve(c,('Proposed',),None,**opts)
    except RuntimeError as err:
        if 'infeasible' not in str(err).lower() or not st.e.witness(c,px.dur):raise
        return dict(status='proof',wall=time.perf_counter()-start,cpu=time.process_time()-cpu)
    wall=time.perf_counter()-start;tm=time.process_time()-cpu
    d=r['methods'].get('Proposed',{}); cert=r['certificates'];win=d.get('winner')
    assert not d.get('timeout') and d.get('screen_attempts',0)<=384
    raw=[v['id'] for v in d.get('events',[]) if v['stage']=='construct']
    picks=d.get('seeds_for_joint',[]);ret=d.get('joint_results',[])
    first=min((k for k in [d.get('seed_best'),*ret[:1]] if k and cert[k]['safe']),key=lambda k:(cert[k]['J'],k),default=None)
    status='ok' if win else ('bad_history' if not r['history']['safe'] else 'no_solution')
    ans=dict(status=status,wall=wall,cpu=tm,loccpu=d.get('local_cpu',0),local=d.get('lt',0),fallback=d.get('fallback',0),choices=d.get('first',[]),checks=d.get('screen_attempts',0),raw=len(raw),unsafe=sum(not cert[k]['safe'] for k in raw),tuned=len(picks),certs=len(cert),history=r['history'],hot=d.get('hot_recovery',False),jobs=r['jobs_hash'],menu=d.get('local_hash'),winner=win,cert=cert.get(win),plan=r['plans'].get(win),initial=cert.get(d.get('seed_best')),first=cert.get(first))
    if arm=='J':ans.update(events=d.get('events',[]),seeds=picks,pool=cert,ret=ret)
    return ans
def save(f,rows):
    p=f.with_suffix('.tmp')
    p.write_bytes(gzip.compress(json.dumps(rows,default=cm.serial,allow_nan=False,separators=(',',':')).encode(),mtime=0))
    p.replace(f)
def stress(t):
    target=D/'stress'/(t+'.gz')
    if target.exists():return
    c=T[t];res={}
    for arm in ['J','G','L4','H4','F4']:
        res[arm]=run(c,arm)
    save(target,res)
    print(t,[(m,z['status'],round(z['wall'],2)) for m,z in res.items()],flush=True)
def warm(k):
    init(k)
    c=C[f'L{k}_120_01']
    for arm in ['J','L4','F4']:
        a=run(c,arm)
        print('warm',k,arm,a['cert']['J'],a['wall'],flush=True)
if __name__=='__main__':
    warm(2)
    with multiprocessing.get_context('fork').Pool(int(sys.argv[1])) as pool:list(pool.imap_unordered(stress,sorted(T,key=lambda t:(T[t]['scene_s'],t))))

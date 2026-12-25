"""Within-input controls. All R8 controls use the same ordering of local representatives."""
from pathlib import Path
import sys,hashlib,gzip,json,random,time
sys.path.insert(0,str(Path(__file__).resolve().parent))
import mpf
from mpf import *
from functools import lru_cache
from dataclasses import replace
from individual import menu_once
from scoring import np, co
from proposed import single_class_counts
variants=['Before','First','Sequential','SeqBefore','NoLocal','OneLevel','Replay']
@lru_cache(None)
def limited(n,dl,tail,an,el):
    forced=len(n)==2 and single_class_counts(local.context(n,dl,tail)[0],px.dur)[0,8:].max()==0
    rule=experiment.rules['Drop98' if forced else 'U24'].active(len(n))
    return menu_once(n,dl,tail,replace(rule,levels=(10000,)))
def once(t):
    if output('Ablation',t).exists():return t
    c=main[t];co.trialcache.clear()
    plant,cl,ini,h,j,H=s.start(c)
    info=dict(jobs=x.schedule_hash(j),tag=t,history=h)
    try:(s.four.lower if s.e.K==4 else s.formal.relax)(c,plant,cl,ini,H)
    except RuntimeError as err:
        if 'infeasible'not in str(err).lower() or not st.e.witness(c,px.dur):raise
        write('Ablation',t,{a:dict(info,arm=a,status='proof',winner=None)for a in variants});return t
    js=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(c['counts']))))
    idx=[(s.pf.indices if s.e.K==4 else x.release_index)(u)for u in js]
    cert={};traces={};plans={};tuned={};rows={}
    def prepare(builder):
        ms=[builder(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],True,'E0')for n in c['counts']]
        md=[{q:recommended.assignment(z,ix,q)for q in v}for v,z,ix in zip(ms,js,idx)]
        return s.Layers(ms,md,j,H,cl,plant,ini,c),st.select(None,None,ms,md,None)[1]['local_hash']
    def certify(p):
        key=x.schedule_hash(p)
        if key not in cert:
            cm.validate(j,p,H,cl)
            L=cm.ledger(j,p,H,cl)
            v,tr=cm.evaluate(c['plant'],L,ini)
            cert[key]=dict(v,switches=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
            traces[key]=L,tr*plant.beta;plans[key]=p
        return key
    def tune(a):
        if a not in tuned:
            p=st.compact(j,plans[a],H,cl,*traces[a]);tuned[a]=certify(p)
            assert cert[tuned[a]]['mapping']==cert[a]['mapping']
        return tuned[a]
    def put(a,ids,check,do=True):
        post=[tune(i)for i in ids] if do else []
        win=min((i for i in ids+post if cert[i]['safe']),key=lambda i:(cert[i]['J'],i),default=None)
        rows[a]=dict(info,arm=a,winner=win,plan=plans.get(win),cert=cert.get(win),status='ok' if win else 'no_solution',
            checks=check,local=len(M.trials) if a!='NoLocal'else 0,menu=menuhash,picks=ids,tuned=len(post),raw=len(ids))
    def combined(kind):
        result,n=M.pool(kind,4)
        ids=[certify(b['plan'])for b in result]
        assert len(set(ids))==len(ids)<=4
        return ids,n
    M,menuhash=prepare(experiment.menu)
    ids,checked=combined('R8')
    put('Replay',ids,checked)
    put('Before',ids,checked,False)
    put('First',ids[:1],M.pool('R8',1)[1])
    put('NoLocal',*combined('G8'))
    # Irreversible per-scene choice. Keep the first prefix-feasible option among the same eight.
    u=np.empty(0,dtype=np.int64);calls=0;sel=[]
    if all(M.ms):
        M.organize()
        for z in M.stages:
            n,ms,md,values,groups,rep=z
            considered=[]
            for key in groups:
                cost=M.trial(z,key)
                if np.isfinite(cost):considered.append((round(cost,10),key))
                if len(considered)==8:break
            for _,key in sorted(considered):
                v=np.concatenate((u,md[ms[key]]));calls+=1
                p,ok=cm.replay(j[:len(v)],v,H,cl)
                if ok:u=v;break
            else:break
        if len(u)==len(j):sel=[certify(p)]
    put('Sequential',sel,calls)
    put('SeqBefore',sel,calls,False)
    M,menuhash=prepare(limited)
    put('OneLevel',*combined('R8'))
    assert set(rows)==set(variants)
    write('Ablation',t,rows)
    return t
def run(k):
    launch(k)
    tags=sorted(t for t in ablate if t.startswith(f'F{k}_'))
    start=time.perf_counter()
    for i,t in enumerate(tags,1):
        once(t)
        if i%10==0:print(i,len(tags),round(time.perf_counter()-start,1),flush=True)
if __name__=='__main__':run(int(sys.argv[1]))

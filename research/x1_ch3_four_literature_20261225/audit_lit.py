"""Solver-free revalidation using the archived independent SciPy expm implementation."""
from pathlib import Path
import sys,hashlib,math,time,collections
from functools import lru_cache
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import v,parts,records,core,ca,supp
sys.path.insert(0,str(v.d.O))
import audit as a,summary
from audit import rv,np
assert 'solver' not in sys.modules and 'standalone' not in sys.modules

@lru_cache(None)
def data(t):
    c=v.cases[t]
    j,H=rv.calendar(c)
    key=(c['plant'],35,c.get('profile'))
    pk,up,inlet,cl,ini=a.history(key,c['history_period'],c['entry_clock'],80)
    assert c['limit_C']==80 and c['ambient_C']==35 and up<=80
    return c,key,j,H,pk,up,inlet,cl,ini

def earliest(j,H,cl,dur):
    # Independent construction of the seeded control, no scheduler imports.
    post=set()
    free=[0,0]
    f0=list(cl)
    p=[]
    for rel,k,d,_,ready in j:
        choices=[]
        for f,dd in enumerate(dur[k]):
            u=int(f>=8)
            e=max(ready,free[u]+5*int(f0[u]!=f))+dd
            while e in post or e+1 in post:e+=1
            if e+2<=d:choices.append((e,f,e-dd,u))
        if not choices:return None
        e,f,s,u=min(choices)
        p.append((f,s,e))
        free[u],f0[u]=e,f
        post.update((e,e+1))
    return np.asarray(p,dtype=np.int64)

def verify_plan(t,h,p,z,cache,origin):
    c,key,j,H,pk0,up0,inlet,cl,ini=data(t)
    assert rv.digest(p)==h and hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==z['mapping']
    if (t,h) not in cache:
        dt,codes,sw=rv.ledger(j,p,H,cl,key)
        J,pk,up,ref,splits=rv.integrate(key,dt,codes,ini,80 if z['safe'] else 1000)
        if not z['safe'] and pk<=80:
            try:rv.integrate(key,dt,codes,ini,80)
            except ValueError as exc:assert str(exc) in ('temperature above limit','uncertified temperature')
            else:raise ValueError(('disputed rejection',t,h))
        cache[t,h]=dict(tag=t,plan=h,valid=int(z['safe']),J=J,ref_J=ref,peak_C=pk,
            upper_C=up if z['safe'] else '',switches=sw,splits=splits if z['safe'] else '',
            error_J=0.,methods=set())
    row=cache[t,h]
    row['methods'].add(origin)
    row['error_J']=max(row['error_J'],abs(row['J']-z['J']))
    assert row['error_J']<1e-6 and abs(row['ref_J']-z['ref'])<1e-6
    assert row['valid']==z['safe'] and row['switches']==z['sw']
    if z['safe']:
        assert z['unc']==0 and max(z['upper'],row['upper_C'])<=80
        assert max(abs(row['peak_C']-z['peak']),abs(row['upper_C']-z['upper']))<1e-6
    return row

def verify_ga(t,r,cache):
    c,key,j,H,pk0,up0,inlet,cl,ini=data(t)
    q,=r['attempts']
    assert q['population']==q['iterations']==100 and len(q['trace'])==101
    seed=int.from_bytes(hashlib.sha256(f"X1-Yao-251225:{t}:{r['trial']}".encode()).digest()[:4],'big')
    assert q['seed']==seed and q['N']==len(j) and q['pc']==0.9 and q['pm']==1/len(j)
    for n,valid,safe,best in q['trace']:
        assert 0<=n<=len(j) and 0<=safe<=valid<=100 and bool(valid)==(n==len(j))
        assert best>=0 and bool(safe)==(best>0)
    assert q['unique_timed']<=sum(z[1]for z in q['trace'])
    assert bool(r['winner'])==bool(safe)
    if safe:assert abs(1/best-r['cert'][r['winner']]['J'])<1e-6
    if r['arm']=='YaoSeed':
        p=earliest(j,H,cl,rv.physics(key)[4])
        assert q['inserted']==(p is not None)
        assert all(x[3]<=y[3]+1e-12 for x,y in zip(q['trace'],q['trace'][1:]))
        if p is not None:
            z=verify_plan(t,q['greedy_hash'],p,q['greedy_cert'],cache,'greedy')
            if z['valid']:assert safe and 1/best<=z['J']+1e-6
    else:assert not q['inserted'] and q['greedy_hash'] is None

def check(t,r,cache):
    c,key,j,H,pk0,up0,inlet,cl,ini=data(t)
    n=r['arm']
    assert v.cases[t]['id']==t and r['jobs']==rv.digest(j) and abs(r['inlet']-inlet)<1e-6
    assert 0<r['cpu']<600 and 0<r['wall']<600
    assert r['status'] in ['proof','empty','timing','thermal','none','ok','uncertain','temperature']
    assert bool(r['proof'])==(r['status']=='proof')
    proof=''
    if r['proof']:
        proof=a.check_demand(r['proof'],c,key,j)
        assert proof in ('weighted','mandatory') and not r.get('attempts')
    if n=='Bridge':
        b=r['row']
        assert abs(b['past']-pk0)<1e-6 and all(b[k]==r[k] for k in ('jobs','status','winner','inlet','cpu','wall'))
        assert b.get('proof')==r['proof'] and b['checks']<=384 and b['local']<=8*len(c['counts'])
        assert len(b['initial'])==len(b['after'])<=4
        for x,y in zip(b['initial'],b['after']):assert r['cert'][x]['mapping']==r['cert'][y]['mapping']
        ids=set(b['initial']+b['after'])
    else:
        ids={q['id']for q in r['attempts']if 'id'in q}
        if not proof:
            if n.startswith('Yao'):verify_ga(t,r,cache)
            if n in ('Zhou','Li'):
                reg=v.read(v.d.S/'support/exact/pilot/algorithm/engine/registration.json')
                assert [(q['rho'],q['adjust'])for q in r['attempts']]==[(rho,adj)
                    for rho in reg['rho_'+n.lower()]for adj in ([False]if n=='Zhou'else [False,True])]
            if n=='CAuWS':
                assert [q['setting'] for q in r['attempts']]==[[4,0],[8,0],[4,4],[8,4]]
                for q in r['attempts']:
                    stats=q['stats']
                    assert stats.get('milp_calls',0)<=stats.get('solver_calls',0)
                    if 'rejected' in q:
                        assert q['why']=='invalid_plan' and 'id'not in q
                        try:rv.ledger(j,np.asarray(q['rejected']),H,cl,key)
                        except ValueError:pass
                        else:raise AssertionError((t,q['setting'],'false rejection'))
    assert set(r['plans'])==set(r['cert'])==ids
    safe=[]
    for h in ids:
        z=r['cert'][h]
        matched=verify_plan(t,h,np.asarray(r['plans'][h]),z,cache,n)
        if matched['valid']:safe.append(h)
    w=min(safe,key=lambda h:(r['cert'][h]['J'],h),default=None)
    assert w==r['winner'] and bool(w)==(r['status']=='ok')
    return proof,bool(w)

def main():
    assert v.cases==v.generate()
    cache={}
    evidence=collections.defaultdict(dict)
    pending={p:(tags,arms) for p,tags,arms in parts()}
    while pending:
        ready=sorted(p for p in pending if p.is_file())
        if not ready:
            if '--watch'not in sys.argv:raise RuntimeError(list(pending))
            time.sleep(4)
        for p in ready:
            for t,runs in records(p,*pending.pop(p)):
                for r in runs:
                    k=r['arm'],r['trial']
                    assert k not in evidence[t]
                    evidence[t][k]=check(t,r,cache)
            print(p.name,'verified',len(cache),flush=True)
    classification=[]
    for t,c in v.cases.items():
        result=evidence[t]
        assert set(result)==set(core+ca+supp)
        lo,step=summary.relaxed(c)if len(c['counts'][0])==2 else (None,None)
        ok=any(s for p,s in result.values())
        proofs=sorted({p for p,s in result.values() if p})
        assert not (ok and (proofs or lo==0))
        status='feasible' if ok else ('infeasible_relaxed'if lo==0 else 'proven_infeasible' if proofs else 'unknown')
        _,_,j,H,pk0,up0,inlet,cl,ini=data(t)
        classification.append(dict(tag=t,series=v.d.series(t),jobs=rv.digest(j),requests=len(j),
            horizon_ticks=H,history_peak_C=pk0,history_upper_C=up0,inlet_C=inlet,relaxed=lo,last_step=step,
            proofs='|'.join(proofs),classification=status))
    for z in cache.values():z['methods']='|'.join(sorted(z['methods']))
    print('PASS',len(cache),max(r['error_J']for r in cache.values()),collections.Counter(r['classification']for r in classification))
    v.write('certificates.csv.xz',[cache[k]for k in sorted(cache)])
    v.write('feasibility.csv',classification)

if __name__=='__main__':main()

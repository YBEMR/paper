"""Verify the archives independently of the GA and Bridge search routines."""
from pathlib import Path
import sys,time,hashlib,collections,math
from functools import lru_cache
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import P,W,v,d,L,arms,seeds,key,cases,kdim,loc,lanes
from pack450 import parts,read
import audit_lit as base
from audit_lit import rv,np,summary
assert 'yao' not in sys.modules and 'solver' not in sys.modules

def digest(pop):return hashlib.sha256(pop.tobytes()).hexdigest()

def random_pop(seed,N):
    # Independent NumPy MT19937 reconstruction. The pinned Numba version takes
    # low bits of one 32-bit draw per device and one per frequency (powers of 2).
    bits=np.random.RandomState(seed).randint(0,2**32,size=(100,N,2),dtype=np.uint32)
    return np.where(bits[:,:,0]&1,8+(bits[:,:,1]&3),bits[:,:,1]&7).astype(np.uint8)

@lru_cache(None)
def earliest(t):
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    return base.earliest(j,H,cl,rv.physics(k)[4])

def reconstruct(t,modes):
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    dur=rv.physics(k)[4]
    clock=list(cl)
    ends=[0,0]
    occupied=set()
    assert len(modes)==len(j)
    p=[]
    for f,(_,kind,due,_,ready)in zip(modes,j):
        assert type(f)==int and 0<=f<=11
        dev=int(f>=8)
        finish=max(ready,ends[dev]+5*int(clock[dev]!=f))+dur[kind,f]
        while finish in occupied or finish+1 in occupied:finish+=1
        assert finish+2<=due
        p.append([f,finish-dur[kind,f],finish])
        occupied.update((finish,finish+1))
        clock[dev]=f
        ends[dev]=finish
    return np.asarray(p,dtype=np.int64)

def passive(t,q,cache,n):
    p=reconstruct(t,q['seen_modes'])
    h=rv.digest(p)
    if (t,h) not in cache:
        c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
        dt,codes,sw=rv.ledger(j,p,H,cl,k)
        J,peak,hi,ref,splits=rv.integrate(k,dt,codes,ini,80)
        cache[t,h]=dict(tag=t,plan=h,valid=1,J=J,ref_J=ref,peak_C=peak,upper_C=hi,
            switches=sw,splits=splits,error_J=0.,methods=set())
    row=cache[t,h]
    row['methods'].add(n+'_seen')
    row['error_J']=max(row['error_J'],abs(row['J']-1/q['seen_fitness']))
    assert row['valid']and row['upper_C']<=80 and row['error_J']<1e-6
    return h

def check_ga(t,r,n,b,initial,with_greedy,cache):
    q,=b['attempts']
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    assert q['seed']==key(t,r)and q['N']==len(j)
    assert q['before']==initial
    assert q['initial']==(with_greedy if 'G'in n else initial)
    assert q['inserted']==('G' in n and earliest(t)is not None)
    if q['inserted']:
        base.verify_plan(t,q['greedy_hash'],earliest(t),q['greedy_cert'],cache,'greedy')
    else:assert q['greedy_hash']is None and q['greedy_cert'] is None
    trace=q['trace']
    assert len(trace)==101 and 0<=q['unique_timed']<=sum(x[1]for x in trace)
    for length,timed,safe,score in trace:
        assert 0<=length<=len(j) and (length==len(j))==bool(timed)
        assert 0<=safe<=timed<=100 and score>=0 and (score>0)==bool(safe)
    assert q['elite_copies']==(sum(row[2]>0 for row in trace[:-1]) if 'E' in n else 0)
    if 'E' in n:
        assert all(a[3]<=b[3] for a,b in zip(trace,trace[1:]))
    scores=[x[3] for x in trace]
    assert q['seen_fitness']==max(scores)
    assert bool(b['winner'])==bool(scores[-1])
    if b['winner']:
        w=b['winner']
        assert abs(b['cert'][w]['J']-1/scores[-1])<1e-6
        assert np.array_equal(np.asarray(b['plans'][w]),reconstruct(t,[x[0] for x in b['plans'][w]]))
    if q['seen_fitness']:
        assert q['seen_generation']==scores.index(q['seen_fitness'])
        return passive(t,q,cache,n)
    assert q['seen_modes']is None and q['seen_generation']is None
    return ''

def check_batch(t,r,batch,cache,history,seen):
    assert list(batch)==loc[t,r][2]
    a=batch['Bridge']
    row=a['row']
    z=dict(a,**{f:row[f]for f in ('status','jobs','winner','cpu','wall','inlet')},proof=row.get('proof'))
    base.check(t,z,cache)
    stable={k:value for k,value in row.items() if k not in ('cpu','wall','extra_ns')}
    assert history.setdefault(t,stable)==stable
    assert all(a['proof']==batch['R']['proof']for n,a in batch.items()if n!='Bridge')
    prescreen=bool(batch['R']['proof'])
    for n in arms[:4]:
        base.check(t,batch[n],cache)
        if prescreen:assert not batch[n]['attempts']
    if prescreen:return
    pop=random_pop(key(t,r),len(base.data(t)[2]))
    initial=digest(pop)
    p=earliest(t)
    if p is not None:pop[0]=p[:,0]
    with_greedy=digest(pop)
    for n in arms[:4]:
        b=batch[n]
        seen[t,r,n]=check_ga(t,r,n,b,initial,with_greedy,cache)
    for x,y in [('R','E'),('G','GE')]:
        a=batch[x]['attempts'][0]
        b=batch[y]['attempts'][0]
        assert a['trace'][0]==b['trace'][0] and a['initial']==b['initial']
        first=next((i for i,s in enumerate(a['trace'])if s[2]),101)
        assert a['trace'][:first+1]==b['trace'][:first+1]
        if first==101:assert a['final']==b['final']
        assert (first<101)==bool(batch[y]['winner'])
    if p is None:
        for x,y in [('R','G'),('E','GE')]:
            a=batch[x]['attempts'][0]
            b=batch[y]['attempts'][0]
            assert a['trace']==b['trace'] and a['final']==b['final']

def main():
    assert v.read(P/'order.json')==lanes
    todo=dict(parts())
    cache={};history={};seen={}
    checked=set()
    while todo:
        ready=sorted(p for p in todo if p.exists())
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(todo))
            time.sleep(3)
        for path in ready:
            for t,r,b in read(path,todo.pop(path)):
                assert (t,r)not in checked
                check_batch(t,r,b,cache,history,seen)
                checked.add((t,r))
            print(path.name,len(checked),len(cache),flush=True)
    assert checked==set(loc)
    ref={x['tag']:x for x in v.csvread(L/'tables/feasibility.csv')}
    rows=[]
    for t,c in sorted(cases.items()):
        row=history[t]
        lo,step=summary.relaxed(c) if kdim(t)==2 else (None,None)
        state='feasible'if row['winner']else'infeasible_relaxed'if lo==0 else'unknown'
        assert state!='unknown' and state==ref[t]['classification'] and row['jobs']==ref[t]['jobs']
        assert not (lo==0 and row['winner'])
        rows.append(dict(tag=t,series=d.series(t),jobs=row['jobs'],requests=len(base.data(t)[2]),
                         relaxed=lo,last_step=step,classification=state))
        assert all(sorted(loc[t,r][2].index(n)for r in seeds)==seeds for n in arms)
    for z in cache.values():z['methods']='|'.join(sorted(z['methods']))
    v.write('certificates.csv.xz',[cache[k] for k in sorted(cache)])
    v.write('passive.csv.xz',[dict(tag=t,trial=r,arm=n,plan=h)for (t,r,n),h in sorted(seen.items())])
    v.write('feasibility.csv',rows)
    print('PASS',len(checked),len(cache),max(z['error_J']for z in cache.values()),
          collections.Counter(z['classification']for z in rows),flush=True)
if __name__=='__main__':main()

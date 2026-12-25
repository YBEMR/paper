"""Two independent switches in the pinned Yao/X1 decoder."""
import sys,time,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import v,key,L
import yao as y
from harness import m,np,px,cm,rv,cert,setup,solve
from seed_extra import Tight
import ga_energy as g
assert Path(y.__file__)==L/'yao.py'
assert y.SIZE==100 and y.GMAX==100 and y.PC==.9

def digest(a):return hashlib.sha256(a.tobytes()).hexdigest()

def variant(name):
    assert name in ('R','G','E','GE')
    inject='G' in name
    elite='E' in name
    def generate(t,c,j,H,cl,pl,ini,trial):
        start=time.perf_counter()
        n=len(j)
        seed=y.seed_id(t,trial)
        assert seed==key(t,trial)
        pop=y.initial(n,seed)
        before=digest(pop)
        inserted=False
        greedy_hash=greedy_cert=None
        if inject:
            u,inserted=y.greedy(j,H,cl,px.dur)
            if inserted:
                pop[0]=u
                p=y.replay(j,u,H,cl)
                greedy_hash=rv.digest(p)
                greedy_cert=cert(c,p,j,H,cl,ini)
        initial_hash=digest(pop)
        fast=Tight(c,j,H,cl,pl,ini)
        memo={}
        trace=[]
        best_score=0.
        best_generation=None
        seen_u=None
        copies=0
        for gen in range(y.GMAX+1):
            if gen:
                copying=elite and fit.max()>0.
                if copying:
                    previous=pop[np.argmax(fit)]
                    copies+=1
                pop=y.evolve(pop,fit,j,px.dur,elite)
                if copying:assert np.array_equal(pop[-1],previous)
            prefix=y.scan(pop,j,H,cl,px.dur)
            timed=np.flatnonzero(prefix==n)
            fit=np.zeros(y.SIZE)
            for i in timed:
                u=pop[i]
                code=u.tobytes()
                if code not in memo:
                    z=fast.score(u)
                    memo[code]=1./z['J'] if z['safe'] else 0.
                fit[i]=memo[code]
            if not gen and inserted:
                ref=1./greedy_cert['J'] if greedy_cert['safe'] else 0.
                assert abs(fit[0]-ref)<1.e-10
            top=float(fit.max())
            if top>best_score:
                # Read-only record. No feedback to the genetic operators.
                best_score=top
                best_generation=gen
                seen_u=pop[np.argmax(fit)].copy()
            trace.append([int(prefix.max()),len(timed),int(np.count_nonzero(fit)),top])
            assert time.perf_counter()-start<600
        if elite:assert top==best_score
        winner=None
        if top>0.:
            winner=y.replay(j,pop[np.argmax(fit)],H,cl)
        why=None if winner is not None else ('deadline' if not memo else 'no_final_feasible')
        # The shared harness scores and certifies the final plan once.
        yield winner,dict(why=why,seed=seed,N=n,before=before,initial=initial_hash,
            final=digest(pop),inserted=inserted,greedy_hash=greedy_hash,greedy_cert=greedy_cert,
            elite_copies=copies,unique_timed=len(memo),trace=trace,seen_generation=best_generation,
            seen_modes=seen_u,seen_fitness=best_score)
    return generate

def prepare(k):
    setup(k)
    # The same upstream tests check failure positions and the positive control.
    y.use_seed=True
    g.Scorer=Tight
    y.warm(k)
    c=v.cases[f'N{k}_120_35_01']
    pl,cl,ini,j,H=m.prepare(c)
    # Check both switch paths on a separate short calendar before measurement.
    j=j[:12].copy()
    j[:,0]=np.arange(12)*1000
    j[:,2]=j[:,0]+900
    j[:,3]=j[:,0]
    j[:,4]=j[:,0]+3
    results=[]
    for name in ('R','E','G','GE'):
        p,q=next(variant(name)('control',c,j,H,cl,pl,ini,0))
        assert p is not None and cert(c,p,j,H,cl,ini)['safe']
        assert q['inserted']==('G'in name) and q['elite_copies']==(100 if 'E'in name else 0)
        results.append(q)
    assert len({z['before'] for z in results})==1
    assert results[0]['initial']==results[1]['initial']!=results[2]['initial']==results[3]['initial']
    print('checks passed',k,flush=True)

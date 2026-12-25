"""J. Yao et al., ISEDA 2025, algorithms 1–3, X1 adaptation.
One byte encodes a (processor, frequency) pair. The primary run is trial 0.
"""
import os,sys,time,hashlib,random,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from harness import v,m,np,cm,px,setup,solve,rv,cert
from numba import njit

SIZE=100
GMAX=100
PC=0.9

def seed_id(t,r):
    return int.from_bytes(hashlib.sha256(f'X1-Yao-251225:{t}:{r}'.encode()).digest()[:4],'big')

@njit
def mode():
    if np.random.randint(2)==0:return np.random.randint(8)
    return 8+np.random.randint(4)

@njit
def initial(n,seed):
    np.random.seed(seed)
    pop=np.empty((SIZE,n),np.uint8)
    for i in range(SIZE):
        for k in range(n):pop[i,k]=mode()
    return pop

@njit
def tournament(fit):
    a=np.random.randint(SIZE)
    b=np.random.randint(SIZE-1)
    if b>=a:b+=1
    return a if fit[a]>=fit[b] else b

@njit
def evolve(pop,fit,j,dur,elite):
    # Permuting the population before uniform tournaments changes no probabilities.
    # Ties go to the first uniformly sampled candidate.
    out=np.empty_like(pop)
    n=len(j)
    for i in range(0,SIZE,2):
        x=tournament(fit)
        y=tournament(fit)
        out[i]=pop[x]
        out[i+1]=pop[y]
        if np.random.random()<PC:
            a=np.random.randint(1,n)
            b=np.random.randint(1,n-1)
            if b>=a:b+=1
            if b<a:a,b=b,a
            out[i,a:b]=pop[y,a:b]
            out[i+1,a:b]=pop[x,a:b]
        for r in range(i,i+2):
            # Exact Bernoulli(1/n) sampling with geometric gaps.
            pos=np.random.geometric(1./n)-1
            while pos<n:
                kind=j[pos,1]
                D=j[pos,2]-j[pos,0]
                f=mode()
                g=mode()
                if abs(dur[kind,g]-D)<abs(dur[kind,f]-D):f=g
                out[r,pos]=f
                pos+=np.random.geometric(1./n)
    if elite and fit.max()>0:out[-1]=pop[np.argmax(fit)]
    return out

@njit
def scan(pop,j,H,cl,dur):
    # Each row has its own stamp. Stop at the first missed deadline.
    # No heat check is needed if fitness is already zero.
    post=np.zeros(H+3,np.int32)
    prefix=np.full(len(pop),len(j),np.int64)
    for r in range(len(pop)):
        free=np.zeros(2,np.int64)
        clocks=cl.copy()
        for i in range(len(j)):
            f=pop[r,i]
            u=int(f>=8)
            e=max(j[i,4],free[u]+5*(clocks[u]!=f))+dur[j[i,1],f]
            while e+2<=j[i,2] and (post[e]==r+1 or post[e+1]==r+1):e+=1
            if e+2>j[i,2]:
                prefix[r]=i
                break
            post[e]=post[e+1]=r+1
            free[u]=e
            clocks[u]=f
    return prefix

@njit
def greedy(j,H,cl,dur):
    post=np.zeros(H+3,np.uint8)
    free=np.zeros(2,np.int64)
    clocks=cl.copy()
    modes=np.zeros(len(j),np.uint8)
    for i in range(len(j)):
        best=H+1
        pick=-1
        for f in range(12):
            u=int(f>=8)
            e=max(j[i,4],free[u]+5*(clocks[u]!=f))+dur[j[i,1],f]
            while e+2<=j[i,2] and (post[e] or post[e+1]):e+=1
            if e+2<=j[i,2] and e<best:
                best=e
                pick=f
        if pick<0:return modes,False
        u=int(pick>=8)
        post[best]=post[best+1]=1
        free[u]=best
        clocks[u]=pick
        modes[i]=pick
    return modes,True

def replay(j,u,H,cl):
    p,ok=cm.replay(j,u.astype(np.int64),H,cl)
    assert ok
    return p

def generate(t,c,j,H,cl,pl,ini,trial):
    seed=seed_id(t,trial)
    n=len(j)
    pop=initial(n,seed)
    inserted=False
    seed_cert=None
    seed_hash=None
    if use_seed:
        u,ok=greedy(j,H,cl,px.dur)
        if ok:
            inserted=True
            pop[0]=u
            p=replay(j,u,H,cl)
            seed_cert=cert(c,p,j,H,cl,ini)
            seed_hash=rv.digest(p)
        from ga_energy import Scorer
        fast=Scorer(c,j,H,cl,pl,ini)
    memo={}
    history=[]
    start=time.perf_counter()
    for g in range(GMAX+1):
        if g:
            pop=evolve(pop,fit,j,px.dur,use_seed)
        prefixes=scan(pop,j,H,cl,px.dur)
        valid=np.flatnonzero(prefixes==n)
        fit=np.zeros(SIZE)
        for r in valid:
            u=pop[r]
            key=u.tobytes()
            if key not in memo:
                if use_seed:
                    z=fast.score(u)
                else:
                    z=cert(c,replay(j,u,H,cl),j,H,cl,ini)
                memo[key]=1./z['J'] if z['safe'] else 0.
            fit[r]=memo[key]
        if not g and inserted:
            assert abs(fit[0]-(1/seed_cert['J'] if seed_cert['safe'] else 0))<1e-10
        history.append([int(prefixes.max()),len(valid),int(np.count_nonzero(fit)),float(fit.max())])
        assert time.perf_counter()-start<600
    best=None
    if fit.max()>0:
        best=replay(j,pop[np.argmax(fit)],H,cl)
        z=cert(c,best,j,H,cl,ini)
        assert z['safe'] and abs(z['J']-1./fit.max())<1e-6
        if use_seed and inserted and seed_cert['safe']:assert z['J']<=seed_cert['J']+1e-6
    why=None if best is not None else ('deadline' if sum(z[1] for z in history)==0 else 'no_final_feasible')
    yield best,dict(seed=seed,iterations=GMAX,population=SIZE,N=n,pc=PC,pm=1./n,why=why,
                    unique_timed=len(memo),trace=history,inserted=inserted,
                    greedy_hash=seed_hash,greedy_cert=seed_cert)

def warm(k):
    c=v.cases[f'N{k}_120_35_01']
    pl,cl,ini,j,H=m.prepare(c)
    pop=initial(len(j),201)
    assert np.array_equal(pop,initial(len(j),201)) and set(pop.ravel())==set(range(12))
    pop=evolve(pop,np.zeros(SIZE),j,px.dur,use_seed)
    u,ok=greedy(j,H,cl,px.dur)
    if ok:pop[0]=u
    prefixes=scan(pop,j,H,cl,px.dur)
    for r,x in enumerate(pop):
        p,good=cm.replay(j,x.astype(np.int64),H,cl)
        assert good==(prefixes[r]==len(j)) and np.count_nonzero(p[:,2])==prefixes[r]
    # A light, separated, 12-job control exercises the positive-fitness branch.
    j=j[:12].copy()
    j[:,0]=np.arange(12)*1000
    j[:,2]=j[:,0]+900
    j[:,3]=j[:,0]
    j[:,4]=j[:,0]+3
    p,z=next(generate('control',c,j,H,cl,pl,ini,0))
    assert p is not None and cert(c,p,j,H,cl,ini)['safe']
    print('control',k,z['trace'][-1],flush=True)

if __name__=='__main__':
    k=int(sys.argv[1])
    use_seed=sys.argv[2]=='YaoSeed'
    assert sys.argv[2] in ('Yao','YaoSeed')
    setup(k)
    warm(k)
    tags=sorted(t for t,c in v.cases.items() if len(c['counts'][0])==k)
    if len(sys.argv)>3:tags=[t for t in tags if t in sys.argv[3:]]
    for trial in range(1 if use_seed else 5):
        random.Random(3174+trial+k).shuffle(tags)
        for i,t in enumerate(tags,1):
            if v.path(sys.argv[2],t,trial).exists():continue
            print(trial,i,t,*solve(t,sys.argv[2],generate,trial),flush=True)

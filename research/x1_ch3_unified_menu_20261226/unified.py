"""Two earliest-availability labels when the ordinary local menu is empty.
The full-flow search, frequency DP and electrothermal acceptance are Three's.
"""
import hashlib,time
from functools import lru_cache
from numba import njit
from method import s,e,x,cm,st,local,np,px,pf,formal
from three import build_menu,ScoreOnly,screen,LIMIT,PATHS

@njit
def prefixes(j,dur,entry):
    # A label holds two absolute availability times. Precharge the first
    # clock transition, so it may overlap idle time exactly as in cm.replay.
    n=len(j)
    cur=np.zeros((2,2),np.int64)
    cur[0,0]=5*int(entry[0]!=7)
    cur[0,1]=5*int(entry[1]!=11)
    parent=np.empty((n,2,2),np.int64)
    buf=np.empty((4,2),np.int64)
    out=np.empty((2,n),np.int64)
    size=1
    edges=0
    for i in range(n):
        ready=j[i,4]
        latest=j[i,2]-2
        k=j[i,1]
        total=2*size
        edges+=total
        for b in range(total):
            p=b//2
            g=cur[p,0];d=cur[p,1]
            if b%2==0:g=max(ready,g)+dur[k,7]
            else:d=max(ready,d)+dur[k,11]
            buf[b,0]=g;buf[b,1]=d
        size=0
        # Among at most four children pick the smallest makespan twice.
        # Lexicographic tie breaking places any dominating point first.
        for slot in range(2):
            pick=-1
            a=0;h=0
            for b in range(total):
                g=buf[b,0];d=buf[b,1]
                done=g if b%2==0 else d
                if done>latest:continue
                if slot and cur[0,0]<=g and cur[0,1]<=d:continue
                if pick<0 or (max(g,d),g,d)<(max(a,h),a,h):
                    pick=b;a=g;h=d
            if pick<0:break
            cur[size,0]=a;cur[size,1]=h
            parent[i,size,0]=pick//2
            parent[i,size,1]=pick%2
            size+=1
        if size==0:return out[:0],edges,i+1
    for z in range(size):
        p=z
        for i in range(n-1,-1,-1):
            out[z,i]=7 if parent[i,p,1]==0 else 11
            p=parent[i,p,0]
    return out[:size],edges,n

def generate(n,dl,tail,extra,log):
    menu=build_menu(n,dl,tail)
    if menu:return menu
    j,H,ix,entry=local.context(n,dl,tail)
    paths,edges,depth=prefixes(j,px.dur,entry)
    kept=[]
    for i,u in enumerate(paths):
        # The two clock labels omit CPU postprocessor contention. Always
        # recheck using the original exact local simulator before admission.
        if not cm.replay(j,u,H,entry)[1]:continue
        q=tuple(np.bincount(j[u==11,1],minlength=len(n)))
        # Negative phase IDs refer only to the stored actual assignment.
        recipe=(7,11,*q,-1-i,*([0]*(len(n)-1)),*n)
        extra[recipe]=u
        kept.append(recipe)
    log.append(dict(n=n,depth=depth,edges=edges,proposed=len(paths),kept=kept,
                    hashes=[x.schedule_hash(extra[q]) for q in kept]))
    return tuple(sorted(kept))

def solve(c):
    s.trialcache.clear()
    start=time.process_time()
    wall=time.perf_counter()
    cm.limit=c['limit_C']
    plant,cl,ini,h,j,H=(s.prepare4 if e.K==4 else formal.setup)(c)
    assert h['safe'] and h['entry_peak']<=cm.limit
    row=dict(jobs=x.schedule_hash(j),past=h['peak'],inlet=h['entry_peak'],winner=None,
             menu=[],checks=0,local=0,initial=[],after=[])
    cert={};plans={}
    def finish(status):
        row['status']=status
        row['cpu']=time.process_time()-start
        row['wall']=time.perf_counter()-wall
        assert row['wall']<600 and row['checks']<=LIMIT and len(row['after'])<=PATHS
        return row,plans,cert
    try:lower=(s.four.lower if e.K==4 else formal.relax)(c,plant,cl,ini,H)
    except RuntimeError as exc:
        proof=s.capacity.witness(c,px.dur)
        if 'infeasible' not in str(exc).lower() or not proof:raise
        row['proof']=proof
        return finish('proof')
    dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    extra={}
    row['prefix']=[]
    @lru_cache(None)
    def build(n):
        return generate(n,dl,tail,extra,row['prefix'])
    ms=[build(tuple(n)) for n in c['counts']]
    row['menu']=list(map(len,ms))
    if not all(ms):return finish('empty')
    sections=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(ms))))
    index=pf.indices if e.K==4 else x.release_index
    md=[{q:extra[q] if q in extra else local.modes(z,ix,q) for q in m} for m,z,ix in zip(ms,sections,[index(u) for u in sections])]
    row['menu_hash']=st.select(None,None,ms,md,None)[1]['local_hash']
    M=ScoreOnly(ms,md,j,H,cl,plant,ini,c)
    seeds=screen(M,ms,md,j,H,cl,row)
    if not seeds:return finish('timing')
    def assess(p):
        k=x.schedule_hash(p)
        if k in cert:return k,None,None
        cm.validate(j,p,H,cl)
        L=cm.ledger(j,p,H,cl)
        v,tr=cm.evaluate(c['plant'],L,ini)
        assert abs(x.ref_fast(j,p,H,cl)-L[2])<1e-7
        if v['safe']:assert not v['unc'] and v['upper']<=cm.limit and v['J']>=lower-1e-7
        plans[k]=p
        cert[k]=dict(v,ref=L[2],sw=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
        return k,L,tr
    for k,L,tr in [assess(p) for p in seeds]:
        row['initial'].append(k)
        q=st.compact(j,plans[k],H,cl,L,tr*plant.beta,rule='Exact')
        k2=assess(q)[0]
        assert cert[k]['mapping']==cert[k2]['mapping']
        row['after'].append(k2)
    assert len({cert[k]['mapping'] for k in row['initial']})==len(row['initial'])
    safe=[k for k,z in cert.items() if z['safe']]
    row['winner']=min(safe,key=lambda k:(cert[k]['J'],k),default=None)
    return finish('ok' if safe else 'uncertain' if any(v['unc'] for v in cert.values()) else 'temperature')

"""Memoized quality study, never used for wall-clock comparisons."""
import sys,multiprocessing,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from scoring import *
def prep(c):
    plant,cl,ini,h,j,H=start(c)
    if not h['safe']:return h,j,None,None
    try:(four.lower if e.K==4 else formal.relax)(c,plant,cl,ini,H)
    except RuntimeError as err:
        if 'infeasible' not in str(err).lower() or not st.e.witness(c,px.dur):raise
        return h,j,None,'proof'
    menus=[];modes=[];width=c['scene_s']*10000
    for n,seg in zip(c['counts'],np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(c['counts']))))):
        m=st.menu(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],True,'E0')
        ix=(pf.indices if e.K==4 else x.release_index)(seg)
        d={q:local.modes(seg,ix,q) for q in m}
        if len(c['counts'])>2:
            uniq={}
            for q in m:uniq.setdefault((q[:e.K+2],d[q].tobytes()),q)
            m=tuple(uniq.values())
        menus.append(m);modes.append(d)
    return h,j,Layers(menus,modes,j,H,cl,plant,ini,c),st.select(None,None,menus,modes,None)[1]['local_hash']
def bundle(c,arms):
    h,j,M,menu=prep(c)
    jobs=x.schedule_hash(j)
    if M is None:
        return {a:dict(status='proof' if menu=='proof' else 'bad_history',jobs=jobs,history=h,menu=None,winner=None) for a in arms}
    cert={};plans={};optimized={};pools={}
    def test(p):
        k=x.schedule_hash(p)
        if k in cert:return k
        cm.validate(j,p,M.H,M.cl)
        L=cm.ledger(j,p,M.H,M.cl)
        v,tr=cm.evaluate(c['plant'],L,M.ini)
        cert[k]=dict(v,switches=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
        plans[k]=p
        return k
    def tune(k):
        if k not in optimized:
            p=plans[k];L=cm.ledger(j,p,M.H,M.cl)
            v,tr=cm.evaluate(c['plant'],L,M.ini)
            z=st.compact(j,p,M.H,M.cl,L,tr*M.plant.beta)
            optimized[k]=test(z)
            assert cert[optimized[k]]['mapping']==cert[k]['mapping']
        return optimized[k]
    def best(a):
        return min((k for k in a if cert[k]['safe']),key=lambda k:(cert[k]['J'],k),default=None)
    out={}
    for a,(kind,nom,lim,nopt) in arms.items():
        if kind not in pools:
            M.trials={}
            q=max(z[2] for z in arms.values() if z[0]==kind)
            v,checks=M.pool(kind,q);pools[kind]=(v,checks,len(M.trials))
        v,checks,nt=pools[kind]
        raw={test(b['plan']):b for b in v[:lim]};ids=list(raw)
        if kind=='G':M.trials={}
        paths={k:r['path']for k,r in raw.items()};score={k:r['score']for k,r in raw.items()}
        picks=M.rank(kind,nom,ids,cert,plans,paths,score,nopt)
        if kind=='G':nt=len(M.trials)
        y=[tune(k) for k in picks];win=best(ids+y)
        assert len(ids)<=20 and len(picks)<=4
        out[a]=dict(status='ok' if win else 'no_solution',history=h,jobs=jobs,menu=menu,winner=win,cert=cert.get(win),plan=plans.get(win),
            raw=len(ids),safe0=sum(cert[k]['safe']for k in ids),tuned=len(picks),local=nt,checks_bound=checks,certs=len(set(ids+y)),initial=cert.get(best(ids)),seeds=ids,picks=picks,ret=y,
            energies=[cert[k]['J'] if cert[k]['safe']else None for k in y],peaks=[cert[k]['peak']for k in y],paths=[paths[k] for k in picks])
    return out
def cross(t,z):
    if group(t)=='validation':return
    b=before(t).get('J',{})
    r=z['J']
    assert r['winner']==b.get('winner'),(t,r['winner'],b.get('winner'),r['status'],b.get('status'))
    if b.get('winner'):assert abs(wl(r,'J')-wl(b,'J'))<1e-8
    if b:
        assert r['status']==b['status']
        assert r['menu']==b.get('menu')
        assert r.get('picks',[])==b.get('seeds',[]),(t,r.get('picks'),b.get('seeds'))
def one(t):
    fn=target/(t+'.gz')
    if fn.exists():return
    tick=time.perf_counter();z=bundle(cases[t],arms)
    if 'J'in z:cross(t,z)
    save(fn,z)
    print(t,round(time.perf_counter()-tick,2),*[round(wl(m,'J'),5)if m['winner'] else '-' for m in z.values()],flush=True)
def launch(k,num,folder='raw',new=None,allow=None,mask=None):
    global arms,target
    arms=methods if allow is None else {a:methods[a]for a in allow};target=P/folder
    if new:cases.update(new)
    tags=[t for t,c in (new or cases).items() if len(c['counts'][0])==k and (not mask or mask(t)) and not (target/(t+'.gz')).exists()]
    init(k)
    tags.sort(key=lambda t:(not t.startswith('P_'),t not in H,not t.startswith('V'), t in T,t))
    warm='L%d_120_01'%k
    z=bundle(cases[warm],arms)
    if 'J' in z:cross(warm,z)
    print('warm',k,len(tags),[(a,wl(v,'J'))for a,v in z.items()],flush=True)
    if num==1:
        for t in tags:one(t)
    else:
        with multiprocessing.get_context('fork').Pool(num) as pool:list(pool.imap_unordered(one,tags))
if __name__=='__main__':launch(int(sys.argv[1]),int(sys.argv[2]))

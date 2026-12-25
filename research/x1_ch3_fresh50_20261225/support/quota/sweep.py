from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rules import *
old={**prev,**thermal}
data=old
target=Q/'raw'
names=['B','C','T','TC','Last','U','Only6','TC1','TC2','TC3','TC4','TC6']
@lru_cache(None)
def menus(n,dl,tail,arm):
    return native(n,dl,tail,True,'E0') if arm=='B' else gen(n,dl,tail,arm)
def bundle(c):
    plant,cl,ini,h,j,H=s.start(c);jobs=x.schedule_hash(j);co.trialcache.clear()
    status=None
    if not h['safe']:status='bad_history'
    else:
        try:(s.four.lower if s.e.K==4 else s.formal.relax)(c,plant,cl,ini,H)
        except RuntimeError as err:
            if 'infeasible' not in str(err).lower() or not st.e.witness(c,px.dur):raise
            status='proof'
    if status:return {a:dict(status=status,jobs=jobs,history=h,menu=None,winner=None)for a in names}
    width=c['scene_s']*10000
    parts=np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(c['counts']))))
    ix=[(s.pf.indices if s.e.K==4 else x.release_index)(v) for v in parts]
    modes=[{}for _ in parts]
    cert={};plans={};optimized={};traces={};bank={}
    def test(p):
        k=x.schedule_hash(p)
        if k not in cert:
            cm.validate(j,p,H,cl);L=cm.ledger(j,p,H,cl)
            v,tr=cm.evaluate(c['plant'],L,ini)
            cert[k]=dict(v,switches=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
            traces[k]=L,tr*plant.beta
            plans[k]=p
        return k
    def tune(k):
        if k not in optimized:
            z=st.compact(j,plans[k],H,cl,*traces[k])
            optimized[k]=test(z)
            assert cert[optimized[k]]['mapping']==cert[k]['mapping']
        return optimized[k]
    def best(a):
        return min((k for k in a if cert[k]['safe']),key=lambda k:(cert[k]['J'],k),default=None)
    def run(ms):
        M=s.Layers(ms,modes,j,H,cl,plant,ini,c)
        menu=st.select(None,None,ms,modes,None)[1]['local_hash']
        v,checks=M.pool('R8',4)
        ids=list(dict.fromkeys(test(b['plan'])for b in v))
        assert len({cert[k]['mapping'] for k in ids})==len(ids)<=4
        z=[tune(k)for k in ids];win=best(ids+z)
        return dict(status='ok' if win else 'no_solution',history=h,jobs=jobs,menu=menu,winner=win,cert=cert.get(win),plan=plans.get(win),
            raw=len(ids),safe0=sum(cert[k]['safe']for k in ids),tuned=len(ids),local=len(M.trials),checks_bound=checks,certs=len(set(ids+z)),picks=ids,
            energies=[cert[k]['J'] if cert[k]['safe']else None for k in z],sizes=list(map(len,ms)))
    out={}
    for a in names:
        ms=[]
        for i,n in enumerate(c['counts']):
            m=menus(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],a);d=modes[i]
            for q in m:
                if q not in d:d[q]=local.modes(parts[i],ix[i],q)
            if len(parts)>2:
                uniq={}
                for q in m:uniq.setdefault((q[:s.e.K+2],d[q].tobytes()),q)
                m=tuple(uniq.values())
            ms.append(m)
        key=tuple(ms)
        if key not in bank:bank[key]=run(ms)
        out[a]=bank[key]
    return out
def same(v,b):
    assert v['status']==b['status'] and v['winner']==b['winner'],(v['status'],b['status'],v['winner'],b['winner'])
    if v['winner']:assert abs(v['cert']['J']-b['cert']['J'])<1e-8
    for key in ('menu','picks','local','energies'):assert v.get(key)==b.get(key),(key,v.get(key),b.get(key))
def one(t):
    path=target/(t+'.gz')
    if path.exists():return
    tick=perf_counter();z=bundle(data[t])
    if t in old:same(z['B'],baseline(t))
    if t in focus:
        direct=rd(Q/'artifacts'/(t+'.gz'))
        for a in names:
            if a in direct:same(z[a],direct[a])
    emit(path,z)
    print(t,round(perf_counter()-tick,2),*[round(s.wl(m,'J'),5)if m['winner'] else '-' for m in z.values()],flush=True)
def launch(k,n,extra=None,opts=None):
    global data,target,names
    if extra is not None:data=extra;target=Q/'new'
    if opts:names=opts
    elif k==2:names=names+['Wide']
    tags=[t for t,c in data.items() if len(c['counts'][0])==k and not (target/(t+'.gz')).exists()]
    init(k); w=bundle(prev['L%d_120_01'%k]);same(w['B'],baseline('L%d_120_01'%k))
    random.Random(8088).shuffle(tags)
    print('warm',k,len(tags),names,flush=True)
    if n==1:
        for t in tags:one(t)
    else:
        with multiprocessing.get_context('fork').Pool(n) as pool:list(pool.imap_unordered(one,tags))
if __name__=='__main__':launch(int(sys.argv[1]),int(sys.argv[2]))

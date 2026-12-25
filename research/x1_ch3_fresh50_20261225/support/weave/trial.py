from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mirror import *
oldopts=['B','F','Mirror','Quota','D','edge','Ecut','Eends','Half','Plain','End','Swap','Two','Broad']
newopts=['B','Mirror','End','Swap','Two']
def buildnew():
    used={(c['deadline_ms'],tuple(map(tuple,c['counts'])))for c in allcases.values()}
    freshw={};src=prev[seven[0]]
    def add(name,ns,dl=19):
        key=dl,tuple(ns)
        if key in used:return 0
        assert all(sum(n)>0 for n in ns)
        used.add(key)
        freshw[name]=dict(src,id=name,counts=list(map(list,ns)),deadline_ms=dl)
        return 1
    q=(36,84);ar=[(a,120-a)for a in [60,66,72,78,84]]
    for a in range(60,85):
        v=(a,120-a)
        add(f'X_left_{a}',[q,v]);add(f'X_right_{a}',[v,q])
    for a,b in itertools.product(ar,repeat=2):add(f'X_mid_{a[0]}_{b[0]}',[a,q,b])
    rng=random.Random(5122603)
    for dl in [19,22]:
        for total in [96,108,120,132]:
            opts=[(a,total-a)for a in range(math.ceil(.28*total),math.floor(.72*total)+1)if (a,total-a)!=q]
            for i in range(24):
                while True:
                    f=rng.sample(opts,2 if i<12 else 3)
                    if add(f'X_mix_{dl}_{total}_{i+1:02d}',f,dl):break
    return freshw
def family(t):
    if t in dev:return 'dev640'
    if t in W:return 'prior160'
    if t in thermal:return 'thermal147'
    if t in fresh:return 'pair221'
    if t in triples:return 'triple120'
    if t in last:return 'final120'
    return '_'.join(t.split('_')[:2])
def one(t):
    fn=target/(t+'.gz')
    if fn.exists():return
    c=data[t];tick=perf_counter()
    old=ref(t) if t in allcases else None
    if old and (old['status'] in ['proof','bad_history']or len(c['counts'][0])==4):
        z={a:old for a in study.names}
    else:
        keys={a:tuple(base.memomenu(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],a)for n in c['counts'])for a in study.names}
        if old and len(set(keys.values()))==1:z={a:old for a in study.names}
        else:
            z=study.bundle(c)
            if old:study.same(z['B'],old)
        if t in seven:
            alt=rd(D/'focus'/(t+'.gz'))
            for a in set(z)&set(alt):study.same(z[a],alt[a])
    s.save(fn,z)
    print(t,round(perf_counter()-tick,2),*[round(s.wl(v,'J'),5)if v.get('winner')else '-' for v in z.values()],flush=True)
def go(n,nw=False):
    global data,target
    target=D/('held'if nw else 'raw');target.mkdir(exist_ok=True)
    data=buildnew() if nw else allcases
    if nw:assert data==json.load(open(D/'held.json'))
    setup_compact=install();study.names=newopts if nw else oldopts
    z=study.bundle(prev[seven[0]]);study.same(z['B'],ref(seven[0]))
    tags=[t for t in data if not (target/(t+'.gz')).exists()]
    random.Random(801).shuffle(tags)
    print('warm',len(tags),study.names,flush=True)
    if n==1:
        for t in tags:one(t)
    else:
        with multiprocessing.get_context('fork').Pool(n)as p:list(p.imap_unordered(one,tags))
if __name__=='__main__':
    if len(sys.argv)==1:
        h=buildnew();print(collections.Counter(family(t)for t in h))
        (D/'held.json').write_text(json.dumps(h,indent=1))
    else:go(int(sys.argv[1]),'held'in sys.argv)

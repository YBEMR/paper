"""Post-hoc isolation of descriptor ranking versus local trial frequency scores.
The same 450 inputs, 80 C, full four-path budget. Run in separate processes."""
from pathlib import Path
import sys,time,random,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b

def jobs():
    rng=random.Random(251225953)
    js=[]
    for k,g,t,m,_ in b.origin.read(b.P/'jobs.json'):
        if g!='main':continue
        names=['RankRef','TrialRef']
        rng.shuffle(names)
        js.append([k,'split',t,m,names])
    rng.shuffle(js)
    assert len(js)==450
    return js

def solve_split(c,name):
    assert name in ('RankRef','TrialRef')
    base=method.s.Layers
    try:
        method.s.Layers=RankRef if name=='RankRef' else TrialRef
        return method.solve(c,'Both')
    finally:
        method.s.Layers=base

def certify():
    import certify as v
    cache={};bounds=[]
    todo={b.filename(j):j for j in jobs()}
    while todo:
        ready=sorted(x for x in todo if x.exists())
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError('missing split data')
            time.sleep(2)
            continue
        for f in ready:
            v.a.check(f,cache)
            bounds.extend(v.grid(b.load(todo.pop(f)),cache))
            if len(todo)%50==0:print('left',len(todo),'checked',len(cache),flush=True)
    b.write('split_audit.csv.xz',[cache[k] for k in sorted(cache)])
    b.write('split_grid.csv.xz',sorted(bounds,key=lambda z:(z['tag'],z['plan'])))
    print('split certified',len(cache),'max error J',max(v['error_J']for v in cache.values()))

if __name__=='__main__':
    b.check()
    if sys.argv[1]=='audit':
        certify()
    else:
        import run,method
        class RankRef(method.s.Layers):
            organize=method.Reference.organize
        class TrialRef(method.s.Layers):
            trial=method.Reference.trial
        k,n=map(int,sys.argv[1:3])
        run.warm(k)
        run.solve=solve_split
        todo=[j for j in jobs()if j[0]==k and not b.filename(j).is_file()]
        t=time.time()
        with mp.get_context('fork').Pool(n) as pool:
            for i,_ in enumerate(pool.imap_unordered(run.work,todo),1):
                if i%25==0 or i==len(todo):print(k,i,len(todo),round(time.time()-t,2),flush=True)

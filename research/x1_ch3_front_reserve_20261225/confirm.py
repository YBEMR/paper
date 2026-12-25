"""Post-hoc paired rerun. Keep thermal trial scoring, optionally simplify G only."""
from pathlib import Path
import sys,time,random,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b

def jobs():
    rng=random.Random(251225959)
    js=[]
    for k,g,t,m,names in b.origin.read(b.P/'jobs.json'):
        names=['Both','Guard','Lite']
        rng.shuffle(names)
        js.append([k,'confirm',t,m,names])
    rng.shuffle(js)
    return js

def solve_arm(c,name):
    if name!='Lite':return method.solve(c,name)
    orig=method.s.Layers
    try:
        method.s.Layers=RankRef
        return method.solve(c,'Guard')
    finally:
        method.s.Layers=orig

def check():
    import certify as v
    cache={}
    todo={b.filename(j):j for j in jobs()}
    while todo:
        ready=sorted(x for x in todo if x.exists())
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError('missing confirmation data')
            time.sleep(2)
            continue
        for f in ready:
            v.a.check(f,cache)
            todo.pop(f)
            if len(todo)%100==0:print('left',len(todo),'checked',len(cache),flush=True)
    b.write('confirm_audit.csv.xz',[cache[k]for k in sorted(cache)])
    print('confirmed',len(cache),'max error J',max(v['error_J'] for v in cache.values()))

if __name__=='__main__':
    b.check()
    if sys.argv[1]=='audit':
        check()
    else:
        import run,method
        class RankRef(method.s.Layers):
            organize=method.Reference.organize
        k,n=map(int,sys.argv[1:3])
        run.warm(k)
        run.solve=solve_arm
        todo=[j for j in jobs()if j[0]==k and not b.filename(j).is_file()]
        t=time.time()
        with mp.get_context('fork').Pool(n) as pool:
            for i,_ in enumerate(pool.imap_unordered(run.work,todo),1):
                if i%50==0 or i==len(todo):print(k,i,len(todo),round(time.time()-t,2),flush=True)

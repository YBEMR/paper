"""Two extra timings per test in randomized AB/BA order. Compare plans with confirmation."""
from pathlib import Path
import sys,time,random,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b
from report import same

def select():
    rng=random.Random(251225968)
    js=[]
    for k,g,t,m,arms in b.origin.read(b.P/'jobs.json'):
        if g!='main':continue
        order=['Both','Guard']
        rng.shuffle(order)
        js.append((k,t,order))
    rng.shuffle(js)
    return js

def one(job):
    k,t,names=job
    base=b.load(lookup[t])['arms']
    out=[]
    for run,order in enumerate((names,names[::-1]),2):
        for i,arm in enumerate(order,1):
            v,_,_=method.solve(cases[t],arm)
            assert same(b.json.loads(b.json.dumps(v,default=method.cm.serial)),base[arm]),(t,arm)
            out.append(dict(tag=t,run=run,position=i,arm=arm,cpu_s=v['cpu'],wall_s=v['wall'],
                            status=v['status'],winner=v['winner'],paths=len(v['after'])))
    return out

if __name__=='__main__':
    import method,run,confirm
    k,n=map(int,sys.argv[1:3])
    run.warm(k)
    cases=run.cases
    lookup={j[2]:j for j in confirm.jobs() if j[3]==800}
    todo=[z for z in select() if z[0]==k]
    t0=time.time()
    result=[]
    with mp.get_context('fork').Pool(n) as pool:
        for i,rows in enumerate(pool.imap_unordered(one,todo),1):
            result.extend(rows)
            if i%25==0 or i==len(todo):print(k,i,len(todo),round(time.time()-t0),flush=True)
    b.write(f'timing{k}.csv',sorted(result,key=lambda r:(r['tag'],r['run'],r['position'])))

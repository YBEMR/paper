"""Replay job ledgers and independently find thresholds for the fine temperature sweep."""
from pathlib import Path
import sys,time,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b
import audit as a
from audit import rv,np
a.cases=b.origin.read(b.P/'cases.json')

def grid(q,cache):
    t=q['tag'];c=a.cases[t]
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    j,H=rv.calendar(c)
    _,hist,entry,cl,ini=a.history(key,c['history_period'],c['entry_clock'],72.5)
    assert max(hist,entry)<=72.5
    for h in sorted(q['cert']):
        r=cache[t,80,h]
        lo=float(r['peak'])
        start=max(725,math.ceil(10*lo))
        assert start==725 or lo>(start-1)/10
        hi=None
        if start<=800:
            if r['valid'] and float(r['upper'])<=start/10:
                hi=r['upper']
            else:
                p=np.asarray(q['plans'][h])
                dt,codes,_=rv.ledger(j,p,H,cl,key)
                energy,obs,hi,_,_=rv.integrate(key,dt,codes,ini,start/10)
                assert abs(energy-r['J'])<1e-6 and hi<=start/10
        assert r['valid']==int(start<=800)
        yield dict(tag=t,plan=h,first_tenth=min(801,start),sample_C=lo,bound_C=hi,history_upper_C=hist)

def main(watch):
    b.check()
    jobs=b.origin.read(b.P/'jobs.json')
    todo={b.filename(z):z for z in jobs}
    cache={};thresholds=[]
    start=time.time()
    while todo:
        files=sorted(f for f in todo if f.exists())
        if not files:
            if not watch:raise RuntimeError('missing raw jobs')
            time.sleep(1)
            continue
        for f in files:
            job=todo.pop(f)
            a.check(f,cache)
            if job[1]=='main':thresholds.extend(grid(b.load(job),cache))
            if len(todo)%50==0:print('left',len(todo),'checked',len(cache),'sec',round(time.time()-start),flush=True)
    b.write('audit.csv.xz',[cache[z] for z in sorted(cache)])
    b.write('thermal_grid.csv.xz',sorted(thresholds,key=lambda v:(v['tag'],v['plan'])))
    print('verified',len(cache),'grid plans',len(thresholds),'max error',max(z['error_J'] for z in cache.values()))
if __name__=='__main__':main('--watch' in sys.argv)

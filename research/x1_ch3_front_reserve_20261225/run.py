"""One warmed process pool for each task dimension. Save only complete groups."""
import sys,time,multiprocessing as mp,json,gzip
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b
from method import solve,e,cm,s
b.check()
cases=b.origin.read(b.P/'cases.json')
jobs=b.origin.read(b.P/'jobs.json')
b.D.mkdir(exist_ok=True,parents=True)

def work(job):
    f=b.filename(job)
    if f.exists():
        b.load(job)
        return
    k,g,t,m,arms=job
    c=dict(cases[t],limit_C=m/10)
    allplans={};cert={};rows={}
    for a in arms:
        r,plans,z=solve(c,a)
        for h,v in z.items():
            if h in cert:assert cert[h]==v
            else:cert[h]=v
        allplans.update(plans)
        rows[a]=r
    result=dict(tag=t,group=g,limit=m/10,arms=rows,plans=allplans,cert=cert)
    payload=json.dumps(result,default=cm.serial,allow_nan=False,separators=(',',':')).encode()
    temp=f.with_suffix('.tmp')
    temp.write_bytes(gzip.compress(payload,compresslevel=2,mtime=0))
    temp.replace(f)

def warm(k):
    e.config(k)
    # Precompile both ranking rules, compare full schedules with the previous implementation.
    c=b.origin.read(b.origin.S/'cases.json')[f'L{k}_120_01']
    for a,old in [('Both','Both'),('NoFront','ColdRank')]:
        first,_,_=solve(c,a)
        prev,_,_=s.solve(c,old)
        assert first['winner'] and all(first[i]==prev[i]for i in ('initial','after','winner','checks','menu_hash'))
    assert solve(c,'Reserve')[0]['winner']
    print('warm',k,flush=True)

if __name__=='__main__':
    k,n=map(int,sys.argv[1:3])
    warm(k)
    targets=[j for j in jobs if j[0]==k and not b.filename(j).exists()]
    t=time.time()
    with mp.get_context('fork').Pool(n) as pool:
        for i,_ in enumerate(pool.imap_unordered(work,targets),1):
            if i%20==0 or i==len(targets):print(k,i,len(targets),round(time.time()-t,2),flush=True)

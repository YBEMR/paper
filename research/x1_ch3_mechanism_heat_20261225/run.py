"""Use separate K=2 and K=4 processes. Each warm worker solves entire paired inputs."""
import sys,os,time,multiprocessing as mp,hashlib,json,gzip,platform
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import design as d
d.check()
D=Path(os.environ.get('WORK',P/'scratch')).resolve()
D.mkdir(parents=True,exist_ok=True)
from solver import solve,e,x,cm
cases=d.read(P/'inputs.json')
jobs=d.read(P/'order.json')
def file(job):
    k,g,t,l,arms=job
    return D/f'{g}-{t}-{l}.gz'
def single(job):
    k,g,t,l,arms=job
    target=file(job)
    if target.exists():return
    c=dict(cases[t],limit_C=l)
    rows={};allplans={};allcert={}
    for arm in arms:
        r,plans,cert=solve(c,arm)
        for key,v in cert.items():
            if key in allcert:assert allcert[key]==v
            else:allcert[key]=v
        allplans.update(plans)
        rows[arm]=r
    data=dict(tag=t,limit=l,group=g,arms=rows,cert=allcert,plans=allplans)
    blob=json.dumps(data,default=cm.serial,allow_nan=False,separators=(',',':')).encode()
    temp=target.with_suffix('.inprogress')
    temp.write_bytes(gzip.compress(blob,compresslevel=2,mtime=0))
    temp.replace(target)
def main(k,n,mode):
    e.config(k)
    old=d.read(d.S/'cases.json')
    for arm in ['Both','Cold']:
        r,_,_=solve(old[f'L{k}_120_01'],arm)
        assert r['winner']
    print('warm',k,flush=True)
    if mode=='test':
        for g,t,l,arms in [('rules','F2_120_19_16',80,['Both','Simple','NoCount']),('heat','F2_160_35_01',76,['Both','Cold'])] if k==2 else [('test','F4_120_35_04',80,['Both','Cold'])]:
            c=dict(d.read(d.F/'study/cases.json')[t],limit_C=l)
            for a in arms:
                r,_,cert=solve(c,a)
                print(t,a,r['status'],r['winner'],cert.get(r['winner']),flush=True)
        return
    todo=[j for j in jobs if j[0]==k and not file(j).exists()]
    start=time.time()
    with mp.get_context('fork').Pool(n) as pool:
        for i,_ in enumerate(pool.imap_unordered(single,todo),1):
            if i%10==0 or i==len(todo):print(k,i,len(todo),round(time.time()-start,2),flush=True)
if __name__=='__main__':
    main(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3] if len(sys.argv)>3 else 'run')

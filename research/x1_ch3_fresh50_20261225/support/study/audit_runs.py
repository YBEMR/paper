import sys,time,gzip
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design import *
sys.path.insert(0,str(R/'exact/pilot'))
import review as rv
from review import np
def check(t,arms):
    c=V.get(t) or T.get(t) or C[t]
    lim=c['limit_C'];j,H=rv.calendar(c)
    key=c['plant'],35,c.get('profile')
    memo={}
    assert len({v.get('menu') for v in arms.values()})==1
    for arm,v in arms.items():
        if v['status']=='proof':continue
        assert v['jobs']==rv.digest(j)
        if v['status']=='bad_history':assert v['history']['peak']>lim
        else:assert v['history']['safe'] and v['history']['upper']<=lim
        if v['status']!='ok':
            assert v.get('winner') is None
            continue
        p,a=v['plan'],v['cert']
        h=rv.digest(p)
        assert h==v['winner'] and a['safe'] and not a['unc']
        z=np.array(p,dtype=np.int64)
        if arm!='witness':assert hashlib.sha256((z[:,0]>=8).tobytes()).hexdigest()==a['mapping']
        if h not in memo:
            cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
            dt,codes,sw=rv.ledger(j,z,H,cl,key)
            memo[h]=(*rv.integrate(key,dt,codes,ini,lim),sw)
        J,pk,up,ref,halves,sw=memo[h]
        assert max(up,a['upper'])<=lim and (arm=='witness' or sw==a['switches'])
        err=[abs(num-a[k]) for k,num in zip(['J','peak','upper'],[J,pk,up])]
        assert max(err)<1e-6,(t,arm,err)
        yield dict(tag=t,arm=arm,hash=h,J=J,peak=pk,upper=up,limit=lim,switches=sw,halves=halves,err_J=err[0],err_peak=err[1],err_upper=err[2])
def audit():
    done=set();rows=[]
    while True:
        for folder in ['stress','quality']:
            for f in sorted((D/folder).glob('*.gz')):
                if f.stem in done:continue
                rows.extend(check(f.stem,json.load(gzip.open(f))))
                done.add(f.stem)
        with open(D/'audit.csv','w',newline='') as w:
            writer=csv.DictWriter(w,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(sorted(rows,key=lambda r:(r['tag'],r['arm'])))
        print('audited',len(done),len(rows),len(set((r['tag'],r['hash']) for r in rows)),max(r['err_J'] for r in rows),flush=True)
        if done==set(V)|set(T)|set(old):break
        if '--monitor' not in sys.argv:raise ValueError('missing trials')
        time.sleep(12)
if __name__=='__main__':audit()

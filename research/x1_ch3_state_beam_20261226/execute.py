"""Each input runs all arms independently, in pre-assigned order, on one CPU."""
import sys,os,json,gzip,fcntl,time,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import S,cases,queue,order,arms,key
from state_search import old,cm,np

def run(t):
    rows={};cert={};plans={}
    for arm in order(t):
        z=old.solve(cases[t],arm)
        r=z['row']
        assert r['status']!='invalid_history'
        assert 0<r['cpu'] and 0<r['wall']<600
        assert r['checks']+r.get('partial',0)<=384
        assert len(r['initial'])<=4
        for h,p in z['plans'].items():
            if h in plans:assert np.array_equal(plans[h],p) and cert[h]==z['cert'][h]
            else:plans[h]=p;cert[h]=z['cert'][h]
        if 'replay' in r:
            x=r.pop('replay')
            r.update(retried=int(x['raised']>0),boost=int(x['passed']))
        rows[arm]=r
    assert len({r['jobs'] for r in rows.values()})==1
    assert len({tuple(r['menu']) for r in rows.values()})==1
    assert len({str(r.get('menu_hash')) for r in rows.values()})==1
    return dict(tag=t,key=key(cases[t]),rows=rows,plans=plans,cert=cert)

def main():
    cpu=int(sys.argv[1])
    os.sched_setaffinity(0,{cpu})
    old.warm(2)
    for a in ['State4','Fixed4','Independent','Sequential']:
        old.solve(cases['n2_01'],a)
    print('warm',cpu,flush=True)
    test=len(sys.argv)>2
    for t in (sys.argv[2:] if test else queue()):
        dest=S/'obs'/(t+'.gz')
        if not test and dest.exists():continue
        with (S/'locks'/t).open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            if not test and dest.exists():continue
            record=run(t)
            b=json.dumps(dict(record,core=cpu),separators=(',',':'),allow_nan=False,default=cm.serial).encode()
            if not test:
                part=dest.with_suffix('.part')
                part.write_bytes(gzip.compress(b,compresslevel=1,mtime=0))
                part.replace(dest)
            print(t,len(record['plans']),round(sum(r['cpu']for r in record['rows'].values()),3),
                  *[record['rows'][a]['status'][0]for a in arms],flush=True)
if __name__=='__main__':main()

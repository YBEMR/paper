"""Actual CPU runs at B=16. Alter only the final width, no change to intermediate selection."""
import sys,os,fcntl,json,hashlib,gzip
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import S,cases,digest,queue,key
from state_search import old,cm,u,screen_for
for n in (1,2,4):
    # Generate the exact same code except the terminal beam size.
    f=old.source(screen_for,[('min(width,u.PATHS) if last','min(width,'+str(n)+') if last')])
    old.solvers['End'+str(n)]=old.with_globals(u.solve,screen=f(16,True))
def main(cpu):
    os.sched_setaffinity(0,{cpu})
    old.warm(2)
    methods=['Unified','Sequential','End1','End2','End4']
    for a in methods:old.solve(cases['n2_01'],a)
    unique={}
    for t,c in cases.items():unique.setdefault(key(c),t)
    assert len(unique)==946
    for t in sorted(unique.values(), key=lambda t:digest(['extra',t])):
        dest=S/'tail'/(t+'.gz')
        if dest.exists():continue
        with (S/'locks'/('t_'+t)).open('a+')as fd:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            if dest.exists():continue
            data={}
            for a in sorted(methods,key=lambda a:digest(['terminal',t,a])):
                z=old.solve(cases[t],a)
                r=z['row']
                assert r['checks']+r.get('partial',0)<=384
                assert all(u.x.schedule_hash(v)==h for h,v in z['plans'].items())
                if 'replay'in r:del r['replay']
                data[a]=dict(row=r,cert=z['cert'])
            b=json.dumps(dict(tag=t,core=cpu,data=data),separators=(',',':'),default=cm.serial,allow_nan=False).encode()
            temp=dest.with_suffix('.part')
            temp.write_bytes(gzip.compress(b,mtime=0));temp.replace(dest)
            print(t,flush=True)
if __name__=='__main__':main(int(sys.argv[1]))

"""Identical DVFS and certification. Keep only the time knots and temperature trace in one solve."""
import sys,inspect,random,os,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import direct
from direct import *
def keep(variant):
    assert x.retime is st.compact
    src=inspect.getsource(st.original)
    if variant:
        u=src.index('            metric=')
        v=src.index('            nomination_time=',u)
        src=src[:u]+'''            ordered=active_policy.order(list(seen),memo,rec["plans"])
'''+src[v:]
    assert src.count('    memo={}')==1
    src=src.replace('    memo={}', '    memo={}\n    saved_curves={}\n    preparing=True')
    key='            v,tr=x.cm.evaluate(case["plant"],L,ini)'
    assert src.count(key)==1
    src=src.replace(key,key+'\n            if preparing:saved_curves[hsh]=(L[0],tr)')
    key='            for key in ordered:'
    src=src.replace(key,'''            preparing=False
            stats["curve_bytes"]=sum(a.nbytes+b.nbytes for a,b in saved_curves.values())
'''+key)
    a=src.index('                    p=rec["plans"][key];L=x.cm.ledger')
    b=src.index('                    z=x.retime',a)
    # The pinned compact() only consumes L[0] and the temperature matrix.
    src=src[:a]+'''                    p=rec["plans"][key]
                    times,trace=saved_curves[key]
                    L=(times,)
                    tr=trace*plant.beta
'''+src[b:]
    ns=dict(st.original.__globals__)
    exec(compile(src,'reuse_temperature_curve','exec'),ns)
    return ns['solve_case']
def prepare():
    ns=dict(direct.solve.__globals__,basecache=keep(False),newcache=keep(True))
    src=inspect.getsource(direct.solve)
    src=src.replace('def solve(c,a):','def repeat_solve(c,a,cache):')
    src=src.replace("fn=st.original if a=='J' else changed","fn=(basecache if a=='J' else newcache) if cache else (st.original if a=='J' else changed)")
    src=src.replace('local=ap.nt,','curve_bytes=z.get("curve_bytes",0),local=ap.nt,')
    exec(compile(src,'clock_repeat','exec'),ns)
    return ns['repeat_solve']
def clock(k):
    if hasattr(os,'sched_setaffinity'):
        allowed=sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{allowed[-1]})
    init(k)
    fn=prepare()
    keys=['J','Jr','R8x3','R8x4','R8x4r','R12x3','R12x4','R12x4r','SN']
    ts=[t for t in bench if len(cases[t]['counts'][0])==k]
    rng=random.Random(2026122537+k);rng.shuffle(ts)
    w=next(t for t in ts if len(cases[t]['counts'])==5)
    for a in keys:fn(cases[w],a.rstrip('r'),a.endswith('r'))
    with open(P/'bench'/f'repeat{k}.csv','w',newline='') as f:
        writer=None
        for i,t in enumerate(ts):
            z=rd(P/'raw'/(t+'.gz'));rng.shuffle(keys)
            for idx,a in enumerate(keys):
                b=a.rstrip('r');v=fn(cases[t],b,a.endswith('r'))
                compare(v,z[b]);assert v['energies']==z[b]['energies']
                r=dict(tag=t,arm=a,rep=1,idx=idx,**{k:v[k] for k in ['wall','cpu','checks','local','raw','tuned','certs','winner','curve_bytes']},J=wl(v,'J'),**v['stages'])
                if writer is None:writer=csv.DictWriter(f,fieldnames=list(r));writer.writeheader()
                writer.writerow(r);f.flush()
            print(t,i+1,flush=True)
if __name__=='__main__':clock(int(sys.argv[1]))

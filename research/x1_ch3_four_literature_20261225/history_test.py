"""Reproduce only the GA runs with intermediate successes and no final solution.
Retain all timed chromosomes for a passive best-seen diagnostic. No selection change.
"""
from pathlib import Path
import sys,json,lzma,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import parts,records,core,v
dest=v.P/'raw'/'intermediate.jsonl.xz'

def selected():
    for path,tags,arms in parts():
        if arms!=core:continue
        for t,runs in records(path,tags,arms):
            for r in runs:
                if r['arm']=='Yao' and r['attempts'] and not r['winner']:
                    q=r['attempts'][0]
                    if any(z[2] for z in q['trace']):yield t,r['trial'],q

def capture():
    import yao as y
    y.setup(4)
    y.use_seed=False
    original=y.cert
    def log(c,p,j,H,cl,ini):
        z=original(c,p,j,H,cl,ini)
        h=y.rv.digest(p)
        schedules[h]=dict(p=p,z=z)
        return z
    y.cert=log
    assert not dest.exists()
    with lzma.open(dest,'wt',encoding='utf-8',preset=4)as stream:
        for t,trial,q in selected():
            c=v.cases[t]
            schedules={}
            assert len(c['counts'][0])==4
            pl,cl,ini,j,H=y.m.prepare(c)
            p,out=next(y.generate(t,c,j,H,cl,pl,ini,trial))
            assert p is None and q==out and len(schedules)==q['unique_timed']
            print(t,trial,len(schedules),flush=True)
            stream.write(json.dumps(dict(tag=t,trial=trial,schedules=schedules,trace=out['trace']),
                        default=y.cm.serial,allow_nan=False,separators=(',',':'))+'\n')

def audit():
    from audit_lit import verify_plan
    cache={}
    rows=[]
    with lzma.open(dest,'rt',encoding='utf-8') as data:
        for line,(t,trial,q) in zip(data,selected(),strict=True):
            z=json.loads(line)
            assert t==z['tag'] and trial==z['trial'] and q['trace']==z['trace']
            assert len(z['schedules'])==q['unique_timed']
            best=min(1/a[3] for a in q['trace'] if a[3])
            gens=[g for g,a in enumerate(q['trace']) if a[2]]
            import numpy as np
            bridge=next(r for p,tags,arms in parts() if arms==core and t in tags
                        for u,runs in records(p,tags,arms) if t==u for r in runs if r['arm']=='Bridge')
            B=bridge['cert'][bridge['winner']]['J']
            valid=[]
            for h,a in z['schedules'].items():
                rec=verify_plan(t,h,np.asarray(a['p']),a['z'],cache,'Yao intermediate')
                if rec['valid']:valid.append(rec['J'])
                rows.append(dict(tag=t,trial=trial,first_safe_gen=min(gens),last_safe_gen=max(gens),
                    plan=h,safe=rec['valid'],peak_C=rec['peak_C'],upper_C=rec['upper_C'],J=rec['J'],
                    best_seen=int(abs(rec['J']-best)<1e-7),Bridge_J=B,
                    saved_pct=100*(1-B/rec['J']) if rec['valid'] else '',error_J=rec['error_J']))
            assert abs(min(valid)-best)<1e-6
            print(t,trial,len(valid),best,B,100*(1-B/best),max(r['error_J']for r in rows))
    v.write('intermediate.csv',rows)

if __name__=='__main__':
    if '--capture'in sys.argv:capture()
    else:audit()

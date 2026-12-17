"""Independent Exact supplement. Run from the research directory using Python 3.12."""
import json,gzip,sys,subprocess,platform,os,csv,time,hashlib
from pathlib import Path
D=Path(__file__).resolve().parents[1]
P=D.parent/'pilot'; L=D.parent/'localstudy'
PANEL=('PLLI','heavy_8','four_mix_8')
OUT=D/'out'

def catalog():
    return list(csv.DictReader((P/'migration.csv').open(encoding='utf-8-sig')))

def child(tags,rep):
    sys.path[:0]=[str(p) for p in (L/'src',P,P.parent/'.pythonlibs')]
    import standalone as a
    import scipy,numba
    a.formal.solve_case=a.solve
    a.x.retime=a.compact
    a.routing.select=a.select
    cases=a.registered_cases()
    for t in tags:
        case=cases[t]
        assert not rep or len(tags)==1 and t in PANEL
        it=a.e.records([case])
        start=time.perf_counter()
        try:
            record=next(it)
            d=a.e.delivery(record)
            elapsed=time.perf_counter()-start
        except RuntimeError as error:
            if 'infeasible' not in str(error).lower():raise
            proof=a.e.witness(case,a.x.px.dur)
            assert proof is not None and t.startswith("mix60_")
            _,entry,ini,h,j,H=a.formal.setup(case)
            d=dict(case=case,history=h,entry=entry,initial_rise_K=ini,H_ticks=H,jobs=j,jobs_hash=a.x.schedule_hash(j),
                   plan=None,winner=None,status='proven_infeasible',diagnosis=proof,certificate=None,search=None)
            record={'certificates':{}}
            elapsed=None
        s=d['search'] or {}; cert=d['certificate'] or {}
        assert not s.get('timeout') and len(record['certificates'])<=24 and s.get('screen_attempts',0)<=384
        seeds=[e['id'] for e in s.get('events',[]) if e['stage']=='construct']
        z=dict(arm='Exact',tag=t,rep=rep,elapsed_s=elapsed,status=d['status'],winner=d['winner'],J=cert.get('J'),
               upper_C=cert.get('upper'),local_hash=s.get('local_hash'),jobs_hash=d['jobs_hash'],seeds=seeds,
               picks=s.get('seeds_for_joint',[]),tuned=s.get('joint_results',[]),certs=len(record['certificates']),
               checks=s.get('screen_attempts',0),limit_C=case['limit_C'])
        assert len(seeds)<=20 and len(z['picks'])<=4
        if d['winner']:assert a.x.schedule_hash(d['plan'])==d['winner'] and cert['safe']
        if rep:
            with gzip.open(L/'out'/f'Exact--{t}.json.gz') as f:ref=json.load(f)['summary']
            for k in ['status','winner','jobs_hash','seeds','picks','tuned','local_hash','checks','certs','J','upper_C']:
                assert z[k]==ref[k],(t,k)
        env=dict(python=platform.python_version(),os=platform.system(),cpu=next((l.split(':',1)[-1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),'unknown'),
                 numpy=a.np.__version__,scipy=scipy.__version__,numba=numba.__version__,
                 threads={k:os.environ[k+'_NUM_THREADS'] for k in ('OPENBLAS','NUMBA','OMP','MKL','BLIS','NUMEXPR')})
        r=dict(summary=z,delivery={k:v for k,v in d.items() if k!='jobs'},certificates=record['certificates'],environment=env)
        path=OUT/(f'cold{rep}--{t}.json.gz' if rep else f'Exact--{t}.json.gz')
        path.write_bytes(gzip.compress(json.dumps(r,default=a.x.cm.serial,allow_nan=False,separators=(',',':')).encode(),compresslevel=3,mtime=0))
        print(t,rep,z['status'],z['J'],elapsed,flush=True)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    data=catalog()
    reg={r['full_input_hash'] for r in data if r['panel']!='controlled'}
    missing=[r['tag'] for r in data if r['panel']=='controlled' and r['full_input_hash'] not in reg]
    assert len(reg)==107 and len(missing)==8
    def invoke(i,*ts):
        subprocess.run([sys.executable,'-I','-S','-B',__file__,str(i),*ts],check=True)
    for i in range(3):
        for tag in PANEL[i:]+PANEL[:i]:invoke(i+1,tag)
    invoke(0,*missing)
if __name__=='__main__':
    if len(sys.argv)>1:child(sys.argv[2:],int(sys.argv[1]))
    else:main()

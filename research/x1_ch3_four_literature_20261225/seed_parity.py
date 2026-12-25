"""Cross-check the lognorm acceleration on every diagnostic originally run with
the looser envelope. These consistency runs never compete for the main-table slot.
"""
from pathlib import Path
import sys,time,os,lzma,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import v,records,parts,supp
from collections import Counter
target=v.P/'raw'/'envelope.jsonl.xz'

def used_standard(r):
    return bool(r['attempts']) and r['attempts'][0].get('envelope') is None

def launch(k):
    import seed_extra as ga
    ga.g.Scorer=ga.Tight
    ga.y.use_seed=True
    ga.setup(k)
    ga.y.warm(k)
    original=Path(os.environ['FIRST'])
    todo={t for t,c in v.cases.items()if len(c['counts'][0])==k}
    while todo:
        ready=sorted(t for t in todo if (original/v.path('YaoSeed',t).name).exists())
        if not ready:
            if '--watch'not in sys.argv:raise RuntimeError('incomplete')
            time.sleep(4)
        for t in ready:
            todo.remove(t)
            f=v.path('YaoSeed',t)
            import gzip
            row=json.loads(gzip.decompress((original/f.name).read_bytes()))
            if used_standard(row)and not f.exists():
                print(k,t,*ga.solve(t,'YaoSeed',ga.generate),flush=True)
    print('complete',k,flush=True)

def subset():
    for path,tags,arms in parts():
        if arms==supp:
            for t,(r,)in records(path,tags,arms):
                if used_standard(r):yield t,r

def pack():
    assert not target.exists()
    temp=target.with_suffix('.tmp')
    with lzma.open(temp,'wt',encoding='utf-8',preset=4) as stream:
        for t,r in subset():
            u=v.load('YaoSeed',t)
            stream.write(json.dumps(u,allow_nan=False,separators=(',',':'))+'\n')

    temp.replace(target)

def check():
    from audit_lit import check as audit
    rows=[];cache={}
    with lzma.open(target,'rt',encoding='utf-8')as data:
        for (t,r),line in zip(subset(),data,strict=True):
            z=json.loads(line)
            assert (z['tag'],z['arm'],z['trial'])==(t,'YaoSeed',0)
            audit(t,z,cache)
            x,y=r['attempts'][0],z['attempts'][0]
            assert y['envelope']=='lognorm'and x['seed']==y['seed'] and x['greedy_hash']==y['greedy_hash']
            J1=r['cert'][r['winner']]['J'] if r['winner']else ''
            J2=z['cert'][z['winner']]['J'] if z['winner']else ''
            rows.append(dict(tag=t,standard_status=r['status'],tight_status=z['status'],
                same_hash=int(z['winner']==r['winner']),standard_J=J1,tight_J=J2,
                standard_cpu=r['cpu'],tight_cpu=z['cpu'],
                same_counts=int(all(a[:3]==b[:3] for a,b in zip(x['trace'],y['trace']))),
                max_fitness_gap=max(abs(a[3]-b[3]) for a,b in zip(x['trace'],y['trace']))))
    print('check',len(rows),Counter((r['same_hash'],r['same_counts'])for r in rows),max(r['max_fitness_gap']for r in rows))
    v.write('envelope.csv',rows)
if __name__=='__main__':
    if '--run'in sys.argv:launch(int(sys.argv[1]))
    elif '--pack'in sys.argv:pack()
    else:check()

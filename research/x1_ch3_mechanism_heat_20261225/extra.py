"""Exploratory controls after the primary runs. Leave locked solver.py unchanged.
Use the same R8 top eight per layer with a pure G score to isolate trial scoring.
"""
from pathlib import Path
from dataclasses import replace
import sys,os,json,random,gzip,lzma
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import design as d
D=Path(os.getenv('WORK',P/'scratch')).resolve()
R=P/'raw'
cases=d.read(P/'inputs.json')

def jobs():
    rng=random.Random(251225736)
    result=[]
    for t,c in sorted(cases.items()):
        if not t.startswith(('F','N2_120_19','N2_120_35','N4_120_35')):continue
        names=['Both','ScoreOnly']
        if t.startswith('N'):names.append('Flat')
        if '_120_19_' in t:names.append('Thin19')
        rng.shuffle(names)
        result.append((len(c['counts'][0]),'extra',t,80,names))
    rng.shuffle(result)
    assert len(result)==250 and sum(len(v[-1])for v in result)==750
    return result

def solve_extra(c,arm):
    if arm not in ('Thin19','ScoreOnly'):return solver.solve(c,arm)
    class ScoreOnly(solver.Layers):
        def trial(self,stage,i):
            return stage[3][i]
    orig=solver.Layers
    rule=solver.Rule
    try:
        solver.Layers=ScoreOnly
        if arm=='Thin19':
            assert len(c['counts'][0])==2 and c['deadline_ms']==19
            solver.Rule=lambda **opts:replace(rule(**opts),levels=(10000,),extended=False)
        row,plans,cert=solver.solve(c,'Two' if arm=='Thin19' else 'Both')
        assert not row['local']
        return row,plans,cert
    finally:
        solver.Layers=orig
        solver.Rule=rule

def files():
    return [D/f'{g}-{t}-{l}.gz' for k,g,t,l,_ in sorted(jobs(),key=lambda j:j[2])]

def archive(mode):
    names=files()
    D.mkdir(exist_ok=True,parents=True)
    for i in range(0,len(names),50):
        f=R/f'extra_{1+i//50:02d}.jsonl.xz'
        nameset=names[i:i+50]
        if mode=='pack':
            assert not f.exists()
            with lzma.open(f,'wb') as out:
                for n in nameset:out.write(gzip.decompress(n.read_bytes())+b'\n')
        with lzma.open(f,'rb') as stream:
            for n,line in zip(nameset,stream,strict=True):
                data=line.removesuffix(b'\n')
                row=json.loads(data)
                assert n.name==f"extra-{row['tag']}-80.gz"
                if mode=='unpack' and not n.exists():n.write_bytes(gzip.compress(data,mtime=0))
                assert gzip.decompress(n.read_bytes())==data

def validate():
    import audit,summary
    cache={}
    for path in files():audit.check(path,cache)
    summary.write('extra_audit.csv.xz',[cache[k]for k in sorted(cache)])
    print('independent replays',len(cache),max(z['error_J']for z in cache.values()))

def report():
    import summary as s
    idx={(r['tag'],r['plan']):r for r in s.read(s.T/'extra_audit.csv.xz')}
    records={}
    for k,g,t,l,names in jobs():
        q=json.load(gzip.open(D/f'{g}-{t}-{l}.gz'))
        b='rules' if t.startswith('F') else 'new'
        prior=json.load(gzip.open(D/f'{b}-{t}-{l}.gz'))
        assert list(q['arms'])==names
        for name,r in q['arms'].items():
            if name in prior['arms']:
                u=prior['arms'][name]
                assert all(u[key]==v for key,v in r.items() if key not in ('cpu','wall'))
            if name=='ScoreOnly':
                assert r.get('menu_hash')==prior['arms']['Both'].get('menu_hash')
            v=q['cert']
            assert min((i for i in s.pool(r) if v[i]['safe']),key=lambda i:(v[i]['J'],i),default=None)==r['winner']
            for i in s.pool(r):
                z=idx[t,i]
                assert abs(float(z['J'])-v[i]['J'])<1e-6 and bool(int(z['valid']))==v[i]['safe']
        records[g,t,l]=q
    out=s.derive(records)
    rows=[]
    for label in sorted({t.rsplit('_',1)[0]for g,t,l in out}):
        subset=[v for (g,t,l),v in out.items() if t.startswith(label+'_')]
        assert len(subset)==50
        for name in sorted(set(subset[0])-{'Both'}):
            rows.append(s.paired(label,subset,name))
    s.write('extra_cases.csv.xz',[v for k in sorted(out) for v in out[k].values()])
    s.write('extra.csv',rows)

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='solve':
        import run,solver
        run.solve=solve_extra
        run.jobs=jobs()
        run.main(int(sys.argv[2]),int(sys.argv[3]),'run')
    elif mode=='audit':validate()
    elif mode=='report':report()
    elif mode in ['pack','unpack','check']:archive(mode)
    else:raise ValueError(mode)

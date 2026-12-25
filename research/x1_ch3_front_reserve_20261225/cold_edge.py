"""Direct repeats of the fine-grid coverage losses from changing the front end."""
from pathlib import Path
import sys,gzip,lzma,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b

def jobs():
    result=set()
    for r in b.read_csv(b.T/'grid_coverage_changes.csv'):
        if r['effect']=='loss' and r['arm'] in ('RankRef','TrialRef','NoFront'):
            result.add((r['tag'],round(float(r['cap_C'])*10)))
    return [[2,'coldedge',t,m,['Both','NoFront','RankRef','TrialRef','Reserve','Guard','Lite','Combined']]for t,m in sorted(result)]

def solve(c,arm):
    import method
    class RankRef(method.s.Layers):
        organize=method.Reference.organize
    class TrialRef(method.s.Layers):
        trial=method.Reference.trial
    orig=method.s.Layers
    try:
        if arm in ('RankRef','Lite'):method.s.Layers=RankRef
        if arm=='TrialRef':method.s.Layers=TrialRef
        return method.solve(c,{'Lite':'Guard','RankRef':'Both','TrialRef':'Both'}.get(arm,arm))
    finally:
        method.s.Layers=orig

def execute():
    import run
    run.warm(2)
    run.solve=solve
    with lzma.open(b.P/'raw'/'cold_edge.jsonl.xz','xb')as out:
        for job in jobs():
            run.work(job)
            out.write(gzip.decompress(b.filename(job).read_bytes())+b'\n')

def verify():
    import certify as v
    cache={};rows=[]
    b.D.mkdir(parents=True,exist_ok=True)
    with lzma.open(b.P/'raw'/'cold_edge.jsonl.xz','rb')as stream:
        for job,line in zip(jobs(),stream,strict=True):
            file=b.filename(job)
            data=line.removesuffix(b'\n')
            if not file.exists():file.write_bytes(gzip.compress(data,mtime=0))
            assert gzip.decompress(file.read_bytes())==data
            q=b.load(job);z=q['cert']
            v.a.check(file,cache)
            for a,r in q['arms'].items():
                h=r['winner']
                rows.append(dict(tag=q['tag'],limit_C=q['limit'],arm=a,status=r['status'],winner=h,
                    min_sample_C=min(z[k]['peak'] for k in r['initial']+r['after']),
                    certified_upper_C=z[h]['upper'] if h else None,J=z[h]['J'] if h else None,
                    paths=len(r['initial']),history_upper_C=cache[q['tag'],q['limit'],r['initial'][0]]['history_upper']))
    b.write('cold_edge.csv',rows)
    b.write('cold_edge_audit.csv',[cache[k] for k in sorted(cache)])
    print('checked',len(rows),len(cache))

if __name__=='__main__':
    if sys.argv[1]=='solve':execute()
    elif sys.argv[1]=='audit':verify()
    else:raise ValueError()

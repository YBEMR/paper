"""Canonical list of runs. DEV checks are never part of a study panel."""
from pathlib import Path
import json,gzip,csv,hashlib
R=Path(__file__).resolve().parent
P=R.parent/'results'
T=R/'tables'
T.mkdir(exist_ok=True)
C=json.loads((R/'cases.json').read_bytes())
panels=json.loads((R/'panels.json').read_bytes())
ablation={t for g,v,i,t in panels if g=='E4'}
five=['MP','Zhou','Li','cauws','niknafs']
names={'MP':'MixedPrefix','Zhou':'Zhou','Li':'Li','cauws':'CAuWS','niknafs':'Niknafs'}
def targets():
    for t in C:
        if t.startswith(('L','D')):
            for a in five+['CAserial']: yield a,t
            if t in ablation:
                for a in ('S','Narrow'):yield a,t
        if t.startswith(('A','B','H')):yield 'MP',t
        if t.startswith('S') or t.startswith('L2_120_'):yield 'Scale',t
def path(a,t):
    return P/a/(t+'.gz')
def fetch(a,t):
    return json.loads(gzip.decompress(path(a,t).read_bytes()))
def devtests():
    for a in ['cauws','niknafs']:
        for t in ('PLLI','same_flow_19'):yield a,'dev'+t
    for a in ('Zhou','Li'):
        for t in ('PLLI','D1_35','PHHI','balanced_hot','same_flow_19'):yield a,'dev'+t
def branches(r):
    yield r['arm'],r
    for name,z in r.get('counterfactuals',{}).items():
        if name=='first' and r['arm']=='S':
            assert z['winner']==r['winner']
            continue
        a='Jfirst' if name=='first' else ('S0' if r['arm']=='S' else 'J0')
        yield a,dict(z,status='safe' if z['winner'] else (r['status'] if r['status']!='safe' else 'no_safe_schedule_found'))
def save(fn,rows):
    rows=list(rows)
    with (T/fn).open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def locked():
    for line in (R/'DESIGN.sha256').read_text().splitlines():
        sha,name=line.split()
        assert hashlib.sha256((R/name).read_bytes()).hexdigest()==sha,name
    assert len(C)==len({json.dumps({k:v for k,v in c.items() if k!='id'},sort_keys=True) for c in C.values()})==502
    assert len(list(targets()))==2212
    assert {t for a,t in targets()}==set(C)

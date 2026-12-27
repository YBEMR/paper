"""Audit the controls and recompute metrics from rounded, human-readable records."""
from pathlib import Path
from collections import Counter,defaultdict
import json,os,csv,statistics,math,hashlib
root=Path(__file__).resolve().parent
tables=Path(os.environ.get('TABLES',root/'tables'))
def rows(name):
    with open(tables/(name+'.csv'))as f:return list(csv.DictReader(f))
def signature(c):
    d={k:v for k,v in c.items()if k!='id'}
    return hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':')).encode()).hexdigest()
m=json.loads((root/'manifest.json').read_bytes())
inputs=m['cases']
assert len(inputs)==len(set(signature(c)for c in inputs.values()))==1850
assert Counter(x['axis']for x in m['layout'])==dict(rate=600,deadline=600,scenes=350)
assert len(m['thermal'])==600
blocks=defaultdict(list)
for x in m['thermal']+m['layout']:
    t=x['tag'];c=inputs[t];i=x['pair'];counts=c['counts'];k=len(counts[0]);r=sum(counts[0])
    assert t==c['id']==f"V{k}_{r}_{c['deadline_ms']}_{c['ambient_C']}_{len(counts)}_{i:02d}"
    assert c['limit_C']==80 and c['scene_s']==1 and c['history_period']==2600
    for v in counts:
        assert len(v)==k and sum(v)==r
        low,high=(3,7)if k==2 else (1,4)
        assert all(low*r<=10*y<=high*r for y in v)
    assert all(x!=y for x,y in zip(counts,counts[1:]))
    if 'axis'in x:
        assert signature(c)==x['input_key'] and c['ambient_C']==35 and k==x['classes']
        assert dict(rate=r,deadline=c['deadline_ms'],scenes=len(counts))[x['axis']]==x['level']
    else:
        assert c['ambient_C']==x['ambient'] and r==x['rate'] and k==2 and c['deadline_ms']==35
    blocks[k,i,r].append(counts)
assert len(blocks)==600
for l in blocks.values():
    full=max(l,key=len)
    assert all(x==full[:len(x)]for x in l)
p=rows('paired');assert len(p)==1850 and set(x['tag']for x in p)==set(inputs)
assert [x for x in p if int(x['deadline_ms'])<=25]==rows('tight')
assert [x for x in p if int(x['ambient'])==40]==rows('hot')
sub={'all':p,'hot':rows('hot'),'tight':rows('tight')}
for r in rows('summary')+rows('panels'):
    if r['panel']not in sub:continue
    g=sub[r['panel']];a=r['arm'];b=r['ref']
    def avg(k):return statistics.mean(float(x[k+'_cpu_ms'])for x in g)
    pairs=[(float(x[a+'_J']),float(x[b+'_J']))for x in g if x[a+'_J']and x[b+'_J']]
    assert int(r['n'])==len(g) and len(pairs)==int(r['paired'])
    assert sum(x[a+'_status']=='ok'for x in g)==int(r['solved'])
    assert sum(bool(x[b+'_J'])and not x[a+'_J']for x in g)==int(r['losses'])
    assert sum(bool(x[a+'_J'])and not x[b+'_J']for x in g)==int(r['gains'])
    for k,z in [('gap_pct',statistics.mean(100*(u/v-1)for u,v in pairs)),
                ('J',statistics.mean(u for u,v in pairs)),('cpu_ms',avg(a)),
                ('cpu_saved_pct',100*(1-avg(a)/avg(b)))]:
        assert abs(float(r[k])-z)<1.e-5,(k,r['panel'],a,b)
for arm in m['arms']:
    for x in p:
        assert bool(x[arm+'_J'])==bool(x[arm+'_winner'])==(x[arm+'_status']=='ok')
        if x[arm+'_J']:assert float(x[arm+'_upper_C'])<=80
print('PASS layout, bounds, prefix pairing and statistics for all, tight and hot panels')

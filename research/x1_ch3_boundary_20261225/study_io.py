"""Boundaries between the frozen inputs, the experiment and the verifier."""
import sys,os,lzma,json
from pathlib import Path
P=Path(__file__).resolve().parent
FR=Path(os.environ.get('FRONT',P.parent/'x1_ch3_front_reserve_20261225')).resolve()
sys.path.insert(0,str(FR))
import batch as b
b.T=P/'tables'
b.T.mkdir(exist_ok=True)
b.check()
for line in (P/'upstream.sha256').read_text().splitlines():
    h,name=line.split('  ')
    assert b.origin.digest(FR/name)==h,name

import mesh
grid=mesh.grid
assert len(grid)==2401
for t,c in grid.items():
    assert all(sum(n)==120 for n in c['counts']) and len(c['counts'])==2
    assert [c[x] for x in ('scene_s','deadline_ms','limit_C','tail_ms','ambient_C')]==[1,19,80,40,35]
    assert t=='B_%d_%d'%tuple(n[0] for n in c['counts'])
ROUNDS=4

def groups():
    for old,tags in mesh.chunks():
        yield P/'raw'/old.name.replace('mesh','join'),old,tags

def records(path):
    with lzma.open(path,'rb') as stream:
        yield from map(json.loads,stream)

def stable(row):
    return {k:v for k,v in row.items() if k not in ('cpu','wall','extra_ns')}

def order(t,i):
    bit=int(t.split('_')[1])+int(t.split('_')[2])
    return ('Guard','Bridge') if (bit+i)%2==0 else ('Bridge','Guard')

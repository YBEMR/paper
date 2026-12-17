"""Check whether a winning pre-DP mapping was still expressible in the other local menu."""
from pathlib import Path
import sys,csv,gzip,json
R=Path(__file__).resolve().parents[1];P=R.parent/'pilot'
sys.path[:0]=list(map(str,[R/'src',P,P.parent/'.pythonlibs']))
from algorithm.algorithm import _worker
e=_worker()
from menus import build
import local
from joint_plant import set_electrical
rows=[]
for tag,a,b in [('D2_25','Exact','OneEach'),('probe2_order10_swap','OneEach','Exact'),('alternate_8@52.9','Exact','OneRecipe')]:
    z=json.load(gzip.open(R/'out'/f'{a}--{tag}.json.gz'))
    s=z['summary'];d=z['delivery'];c=d['case']
    set_electrical(e.x.VAR[c['plant']])
    assert c['plant'].endswith('E0') and s['winner'] in s['tuned']
    parent=s['picks'][s['tuned'].index(s['winner'])]
    seq=next(r['origin'] for r in d['search']['events'] if r['stage']=='construct' and r['id']==parent)
    for i,raw in enumerate(seq):
        v=tuple(raw);n=tuple(c['counts'][i]);dl=c['deadline_ms']*10;tail=c['tail_ms']*10
        out,stats=build(n,dl,tail,'E0')
        assert v in out[a]
        j,H,ix,entry=local.context(n,dl,tail)
        def freq(q):return local.modes(j,ix,q)
        def mapping(q):return (freq(q)>=8).tobytes()
        ma=mapping(v);fr=freq(v).tobytes()
        r=dict(tag=tag,source=a,other=b,source_seed=parent,scene=i+1,recipe=' '.join(map(str,v)),
               src_menu=len(out[a]),other_menu=len(out[b]),same_freq=sum(freq(q).tobytes()==fr for q in out[b]),
               same_mapping=sum(mapping(q)==ma for q in out[b]))
        rows.append(r)
    print(tag,[(r['scene'],r['recipe'],r['same_freq'],r['same_mapping']) for r in rows if r['tag']==tag and r['same_freq']==0])
with (R/'tables/trace.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)

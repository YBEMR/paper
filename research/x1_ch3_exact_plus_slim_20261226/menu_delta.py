"""For every Lean / Exact+ success reversal, locate the winning assignment in the other local menu."""
import sys,os,json,lzma
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['PAIR']]
import follow as second
import records as rec
import follow_records as more
from follow import *
import pairdata as d
sys.path[:0]=[os.environ['HU'],str(d.entry.parent),os.environ['X1_LIBS']]
import standalone as st
import variants as vr
import numpy as np
def get(tags):
    result={t:{}for t in tags}
    for module,conf in [(rec,pilot),(more,second)]:
        rec.cases,rec.paired=conf.cases,conf.paired
        for b in module.batches():
            ids=b[1] if module==more and b[2]else b[1][1]
            if not set(ids).intersection(tags):continue
            it=more.expand(b)if module==more else rec.prior.expand(b[1])
            with lzma.open(b[0])as lines:
                for (t,x),line in zip(it,lines,strict=True):
                    if t not in tags:continue
                    data,plans,_=rec.decode(t,x,json.loads(line))
                    for a in ('ExactPlus','Lean'):
                        if a in data:result[t][a]=(data[a]['row'],plans)
    return result
def build(t,a,r):
    vr.enable(C[a]);local=st.local
    c=cases[t];dl,tail=c['deadline_ms']*10,c['tail_ms']*10
    ms=[];modes=[];splits=[]
    for count in c['counts']:
        n=tuple(count)
        menu=local.exact_menu(n,dl,tail)
        j,H,ix,entry=local.context(n,dl,tail)
        m={q:local.modes(j,ix,q)for q in menu}
        if len(c['counts'])>2:
            distinct={}
            for q in menu:distinct.setdefault((q[:2+len(n)],m[q].tobytes()),q)
            menu=tuple(distinct.values())
        ms.append(menu);modes.append(m);splits.append(len(j))
    assert [len(menu) for menu in ms]==r['layers'],(t,a,[len(menu)for menu in ms],r['layers'],r['menu'])
    assert st.select(None,None,ms,modes,None)[1]['local_hash']==r['menu_hash'],(t,a)
    return [[m[q]for q in menu]for m,menu in zip(modes,ms)],splits
def row(t,data):
    a,b=sorted(data,key=lambda k:not data[k][0]['winner'])
    x,plans=data[a];y=data[b][0]
    assert x['winner']and not y['winner']and y['status']=='timing'
    h=x['winner']
    if h not in x['initial']:h=x['picks'][x['after'].index(h)]
    own,ns=build(t,a,x);other,ns2=build(t,b,y);assert ns==ns2
    exact=np.split(np.array(plans[h][0]),np.cumsum(ns)[:-1])
    assert all(any(np.array_equal(i,p) for i in m) for m,p in zip(own,exact))
    missing_m=[];missing_f=[]
    for j,(m,p) in enumerate(zip(other,exact),1):
        if not any(np.array_equal(i,p)for i in m):missing_f.append(j)
        if not any(np.array_equal(i>=8,p>=8)for i in m):missing_m.append(j)
    assert set(missing_m)<=set(missing_f)
    def encode(z):return '|'.join(map(str,z))
    return dict(tag=t,classes=dim(t),scenes=len(ns),success=a,failed=b,fail_status=y['status'],
        ncheck_win=x['checks'],ncheck_failure=y['checks'],supp_win=len(x['prefix']),supp_failure=len(y['prefix']),
        seed=h,winner=x['winner'],missing_mapping=encode(missing_m),missing_modes=encode(missing_f),
        sizes_win=encode(x['layers']),sizes_failure=encode(y['layers']))
tags=[r['tag']for r in read(out/'changes.csv')if r['arm']=='Lean']
def trace(k):
    selected=[t for t in tags if dim(t)==k]
    records=get(selected)
    if k==4 and selected:
        profile,={cases[t]['profile']for t in selected}
        st.e.four.activate(profile)
    return [row(t,records[t])for t in selected]
if __name__=='__main__':
    # JIT-compiled platform constants must never cross task dimensions.
    import subprocess
    file=S/'logs/menu_four.json'
    if '--four'in sys.argv:
        file.write_text(json.dumps(trace(4)))
    else:
        subprocess.run([sys.executable,'-ISB',str(Path(__file__).resolve()),'--four'],check=True)
        rows=trace(2)+json.loads(file.read_text())
        assert len(rows)==len(tags)
        write(out/'menu_delta.csv',rows)
        print('Matched menus',len(rows))

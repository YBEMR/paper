"""Trace and baseline checks shared by the archive and the CSV analysis."""
from pathlib import Path
import sys, random, json, hashlib, math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
Q,F,C,P=io.ARMS
def chosen(v):
    return sorted(sorted(range(len(v)),key=lambda i:(round(v[i],10),i))[:2])
def best(a,keys):
    return min((h for h in keys if a['cert'][h][0]),key=lambda h:(a['cert'][h][1],h),default=None)
def joule(a):
    return a["cert"][a["winner"]][1] if a["winner"] else None
def check(t,d,prev,m):
    case=m['cases'][t]
    info=m['meta'][t]
    raw=json.dumps({k:v for k,v in case.items() if k!='id'},sort_keys=True,separators=(',',':'))
    assert t==case['id'] and d['input']==prev['input']==hashlib.sha256(raw.encode()).hexdigest()
    q,f,c,p=(d["arms"][k] for k in io.ARMS)
    diag=d['all4']
    order=list(io.ARMS);random.Random("potential-v1:"+t).shuffle(order)
    assert list(d['arms'])==order and (d['core']<6)==(len(case['counts'][0])==2)
    assert set(d["plans"])=={a['winner'] for a in (q,f,c,p)}-{None}
    for k in (Q,F,C):
        assert io.slim(d["arms"][k])==io.slim(prev["arms"][k]),(t,k,"historical mismatch")
    assert all(d['plans'][h]==plan for h,plan in prev['plans'].items())
    assert len(d.get('repeat',[]))==(3 if (info['pair']-1)%10==0 else 0)
    for i,rr in enumerate(d.get('repeat',[]),1):
        assert list(rr)==order[i:]+order[:i] and all(x["cpu"]>0 and x["wall"]>0 for x in rr.values())
    pool=[a for a,b in q['pairs']]
    assert len(pool)==len({q['cert'][h][4] for h in pool})<=4
    assert [a for a,b in diag["pairs"]]==pool
    assert p['checks']==q['checks']==diag['checks']
    assert c['pairs']==f['pairs'][:2]==diag['pairs'][:2] and f['pairs']==diag['pairs'][:len(f['pairs'])]
    assert all(p.get(x)==q.get(x)==diag.get(x) for x in ("jobs","menu","inlet"))
    if pool:
        r=diag['rank'];s=p['rank']
        assert r['pool']==s['pool']==pool and r['ids']==s['ids']==chosen(r["values"])
        assert p['pairs']==[diag["pairs"][i] for i in r['ids']]
        if len(pool)>2:
            assert r["values"]==s["values"] and r["states"]==s["states"]>0
        else:
            assert not s["values"] and s["states"]==0
        for fixed,v,dense in zip(r["fixed"],r["values"],r["dense"]):
            assert 0<dense<=v+1e-8 and v<=fixed+1e-8
    else:
        assert p['status']==q['status'] and not p['pairs']
    for name,a in list(d["arms"].items())+[('All4',diag)]:
        w=a['winner'];keys=a['cert'];tuned=[y for x,y in a['pairs']]
        assert a['cpu']>0 and a['wall']>0 and 0<=a["checks"]<=384
        assert all(a.get(x)==q.get(x) for x in ("jobs","menu","inlet"))
        if name==Q or (name==F and best(a,tuned) is None):tuned+=[x for x,y in a['pairs']]
        assert set(keys)==set(tuned) and w==best(a,keys)
        assert all(v[1]>0 and (not v[0] or max(v[2:4])<=80.) for v in keys.values())
        for h,y in a['pairs']:
            assert keys[y][4]==q['cert'][h][4]
            if name!=Q:
                assert keys[y]==diag['cert'][y] and [h,y] in diag['pairs']
        if a["status"]=="proof":
            assert not keys and a["proof"]["weighted_tick_capacity"]<a["proof"]["weighted_tick_demand"]
        else:
            assert a["status"]==("ok" if w else "temperature" if keys else "timing" if a["checks"] else "empty")
        assert sum(len(z) for z in a['slots'])==3*len(a['slots'])
        if name!=Q:assert len(a['pairs'])<=len(a['slots'])<=2*len(a['pairs'])
    assert not c['winner'] or c['winner']==f['winner']
    # All4 is a comparator among four local-frequency plans, not the global optimum.
    if p['winner'] or c['winner']:
        assert diag['winner'] and all(joule(diag)<=joule(a)+1e-9 for a in [c,p] if a['winner'])
    return True

def validated(m):
    ids=set()
    prev=io.read(io.BASE/'observations')
    for (t,d),(old,prevd) in zip(io.read(),prev,strict=True):
        assert t==old and d["input"] not in ids
        ids.add(d["input"])
        assert check(t,d,prevd,m)
        yield t,d
    assert len(ids)==4450

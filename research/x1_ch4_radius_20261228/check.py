"""Cross-check each input, each search domain, the prior P2 and the reconstructed Full."""
from pathlib import Path
import sys,hashlib,json,math,random,lzma
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
from protocol import ARMS,RADII,order,sample,PRIOR
def best(a,keys):
    return min((h for h in keys if a["cert"][h][0]),
               key=lambda h:(a["cert"][h][1],h),default=None)
def energy(a):
    return a["cert"][a["winner"]][1] if a["winner"] else None
def check(t,d,old,m):
    c=m["cases"][t]
    data=json.dumps({k:v for k,v in c.items() if k!="id"},sort_keys=True,separators=(",",":"))
    assert t==c["id"] and d["input"]==old["input"]==hashlib.sha256(data.encode()).hexdigest()
    A=d["arms"]
    q=A['QLDP']
    pool=[p for p,h in q['pairs']]
    assert (d["core"]<6)==(len(c["counts"][0])==2)
    assert list(A)==order(t,0)
    assert set(d["plans"])=={y['winner'] for y in A.values()}-{None}
    for name,key in (("QLDP","F4"),("P2","P")):
        a=A[name]
        assert io.slim(a)==io.slim(old["arms"][key]),(t,name,"diff from 1fb4073")
        if a["winner"]: assert d["plans"][a["winner"]]==old["plans"][a["winner"]]
    assert len(pool)==len({q["cert"][x][4] for x in pool})<=4
    for name,a in A.items():
        assert 0<=a['checks']==q['checks']<=384
        assert all(a.get(k)==q.get(k) for k in ("jobs","menu","inlet"))
        assert all(math.isfinite(y) and y>=0 for y in io.times(a).values())
        assert a['wall']>0 and a['cpu']>0
        keys=a['cert']; w=a['winner']
        tuned=[h for p,h in a['pairs']]
        assert set(keys)==set(tuned+(pool if name=='QLDP' else []))
        assert w==best(a,keys)
        for v in keys.values():
            assert 0<v[1]<math.inf and (not v[0] or max(v[2:4])<=80)
        for p,h in a['pairs']:
            assert q['cert'][p][4]==keys[h][4]
        if a['status']=='proof':
            assert not keys and a['proof']['weighted_tick_capacity']<a['proof']['weighted_tick_demand']
        else:
            assert a['status']==('ok' if w else 'temperature' if keys else 'timing' if a['checks'] else 'empty')
        if name in RADII:
            assert len(tuned)<=len(a['slots'])<=2*len(tuned)
            for u,n,x in a['slots']:
                assert u in (0,1) and 0<x<=n
                if RADII[name]>=(7 if u==0 else 3): assert x==n
        else: assert not a['slots']
        if name=='QLDP' or not pool:continue
        info=a["rank"]
        ids=info["ids"]
        assert info["pool"]==pool and [pool[i] for i in ids]==[p for p,h in a['pairs']]
        if len(pool)>2:
            v=info['values']
            assert len(v)==len(pool) and all(0<x<math.inf for x in v)
            assert ids==sorted(sorted(range(len(v)),key=lambda i:(round(v[i],10),i))[:2])
        else: assert ids==list(range(len(pool))) and info['states']==0 and not info['values']
        assert all(info[x]==A["P2"]["rank"][x] for x in ("pool","ids","values","states"))
    # Full used only the two selected seeds, not QLDP's actual output.
    full=A['Full']
    for p,h in full['pairs']:
        assert [p,h] in q["pairs"] and full["cert"][h]==q["cert"][h]
    assert full["winner"]==best(q,[h for p,h in q["pairs"] if p in {s for s,z in A["P2"]["pairs"]}])
    assert all(full[k]==A["Grid"][k] for k in ("status","pairs","cert","winner")),(t,"grid")
    L=[A[v]['slots'] for v in RADII]
    for rows in zip(*L,strict=True):
        assert len({(u,n) for u,n,x in rows})==1 and [x for u,n,x in rows]==sorted(x for u,n,x in rows)
    return True

def validated(m):
    hashes=set()
    for (t,d),(u,o) in zip(io.read(),io.read(PRIOR/"observations"),strict=True):
        assert t==u and d['input'] not in hashes
        hashes.add(d['input'])
        assert check(t,d,o,m)
        yield t,d
    assert len(hashes)==4450

def rotations(m):
    with lzma.open(io.ARCH/"repeats.jsonl.xz","rt") as stream:
        rows=[json.loads(z) for z in stream]
    assert len(rows)==445 and [t for t,x in rows]==sorted(t for t,x in m["meta"].items() if sample(x))
    for t,reps in rows:
        assert len(reps)==2
        for i,row in enumerate(reps,1):
            assert list(row)==order(t,i)
            assert all(y["cpu"]>0 and y["wall"]>0 for y in row.values())
    return dict(rows)

if __name__=="__main__":
    print("PASS",sum(1 for x in validated(io.manifest())),"inputs, identical seeds, priors and all-frequency backends")

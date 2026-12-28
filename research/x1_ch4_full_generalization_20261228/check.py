"""Validate a new input panel, the two paired solves and map-level decisions."""
from pathlib import Path
import os,sys,json,math,hashlib,collections,lzma
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
from protocol import ARMS,order,FIXED
def key(c):
    return hashlib.sha256(json.dumps({k:v for k,v in c.items() if k!='id'},sort_keys=True,separators=(',',':')).encode()).hexdigest()
def identity(c):
    return (c["plant"],c["history_period"],c["entry_clock"],c["limit_C"],c["scene_s"],c["tail_ms"],
            c["ambient_C"],c["deadline_ms"],tuple(map(tuple,c["counts"])))
def initial_pair(c):return tuple(map(tuple,c["counts"][:2]))
def design(m):
    base=lzma.open(FIXED/"manifest.json.xz","rb").read()
    assert hashlib.sha256(base).hexdigest()==m["prior_4450"]
    old=json.loads(base)
    A,B=m['cases'],old['cases']
    assert len({identity(v) for v in A.values()})==2600
    assert not set(map(identity,A.values())) & set(map(identity,B.values()))
    assert not set(map(initial_pair,A.values())) & set(map(initial_pair,B.values()))
    assert set(A)==set(m['meta'])
    # Match the prior design cell by cell, allowing only ID and randomized counts to differ.
    def projection(M,g):
        result={}
        for t,r in M['meta'].items():
            if r['group']!=g:continue
            c=M['cases'][t]
            cells=(r['pair'],len(c['counts']),len(c['counts'][0]),sum(c['counts'][0]),c['deadline_ms'],c['ambient_C'])
            assert cells not in result
            result[cells]=(identity(c)[:-1],sorted(r['panels']))
        return result
    assert projection(m,"fresh")==projection(old,"original")==projection(old,"holdout")
    assert projection(m,"hot")==projection(old,"hot")
    assert len(m['blocks'])==100 and len(m['hot_base'])==50
    for k in (2,4):
        blocks=[b for label,b in m['blocks'].items() if label.startswith(str(k)+'_')]
        assert len({tuple(map(tuple,b[:2])) for b in blocks})==50
    assert len(m["layout"])==1550 and len(m["thermal"])==600
    for r in m["layout"]:assert key(A[r['tag']])==r["input_key"]
    assert len({r["tag"] for r in m["layout"]+m["thermal"]})==1850
    for t,c in A.items():
        assert c["id"]==t and c["scene_s"]==1 and c['limit_C']==80
        assert all(a!=b for a,b in zip(c['counts'],c['counts'][1:]))
        assert len({sum(v) for v in c['counts']})==1

def best(y):
    return min((h for h,v in y["cert"].items() if v[0]),key=lambda h:(y["cert"][h][1],h),default=None)
def energy(y):
    if y["winner"]:return y["cert"][y["winner"]][1]
def check(t,d,m):
    c=m['cases'][t]
    assert d["input"]==key(c) and (d["core"]<6)==(len(c["counts"][0])==2)
    assert list(d["arms"])==order(t,0) and list(d["repeat"])==order(t,1)
    assert d["repeat_signature"]==io.fingerprint(d)
    q,p=[d["arms"][a] for a in ARMS]
    assert {q["winner"],p["winner"]}-{None}==set(d["plans"])
    assert all(q.get(k)==p.get(k) for k in ("jobs","menu","inlet","checks"))
    pool=[s for s,h in q["pairs"]]
    assert len(pool)==len({q["cert"][s][4] for s in pool})<=4
    assert 0<=q['checks']<=384
    for name,a in d["arms"].items():
        for times in (io.times(a),d["repeat"][name]):
            assert times["cpu"]>0 and times["wall"]>0 and all(math.isfinite(v) and v>=0 for v in times.values())
        keys=a["cert"]
        assert a['winner']==best(a)
        assert set(keys)=={h for s,h in a['pairs']} | (set(pool) if name=="QLDP" else set())
        if a["status"]=="proof":
            assert not keys and a["proof"]["weighted_tick_capacity"]<a["proof"]["weighted_tick_demand"]
        else:
            assert a["status"]==("ok" if a["winner"] else "temperature" if keys else "timing" if a["checks"] else "empty")
        for s,h in a['pairs']:
            assert q['cert'][s][4]==keys[h][4] and q['cert'][h]==keys[h]
        for v in keys.values():
            assert 0<v[1]<math.inf and (not v[0] or max(v[2:4])<=80.)
    if pool:
        r=p['rank'];v=r['values']
        assert r['pool']==pool
        if len(pool)>2:
            assert len(v)==len(pool) and all(0<x<math.inf for x in v) and r["states"]>0
            idx=sorted(sorted(range(len(v)),key=lambda i:(round(v[i],10),i))[:2])
        else:
            assert not v and r['states']==0
            idx=list(range(len(pool)))
        assert r["ids"]==idx and p['pairs']==[q['pairs'][i] for i in idx]
    else:assert not p["pairs"]
    if p["winner"]:assert q["winner"] and energy(q)<=energy(p)+1e-9
    return True
def validated(m):
    design(m)
    seen=set()
    for t,d in io.read():
        assert t not in seen and check(t,d,m)
        seen.add(t)
        yield t,d
    assert seen==set(m["cases"])
if __name__=="__main__":
    m=io.manifest()
    design(m)
    print("PASS no duplicate inputs, no prior first pair and unchanged cell structure")

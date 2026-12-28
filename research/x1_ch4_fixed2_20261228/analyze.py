"""All methods were rerun. Replay only the explicitly marked counterfactuals."""
from pathlib import Path
from collections import Counter, defaultdict
from statistics import fmean, median
import sys, random, math, json, hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as io
from records import ARMS,GROUPS,write
M=io.manifest()
Q,F,C=ARMS
names={Q:"QLDP",F:"F-QLDP",C:"C"}
def rnd(x):
    return round(x,9)
def pct(a,b):
    return rnd(100*a/b) if b else None
def average(a):
    return rnd(fmean(a)) if a else None
def decrease(a,b):
    return pct(sum(b)-sum(a),sum(b)) if b else None
def key(c):
    s=json.dumps({k:v for k,v in c.items() if k!="id"},sort_keys=True,separators=(",",":"))
    return hashlib.sha256(s.encode()).hexdigest()
def best(r,keys):
    return min((h for h in keys if r["cert"][h][0]),key=lambda h:(r["cert"][h][1],h),default=None)
def loc(r):
    w=r["winner"]
    for i,(p,q) in enumerate(r["pairs"],1):
        if w==q:return "tuned",i
        if w==p:return "initial",i
    assert w is None
    return "",0
def val(r):
    return r["cert"][r["winner"]][1] if r["winner"] else None

def verify(t,d,c):
    arms=d['arms']
    q,f,u=(arms[a] for a in ARMS)
    assert t==c["id"] and d["input"]==key(c)
    order=list(ARMS)
    random.Random("paired-C:"+t).shuffle(order)
    assert list(arms)==order and (d["core"]<6)==(len(c['counts'][0])==2)
    assert set(d["plans"])=={r['winner'] for r in arms.values()}-{None}
    for a,r in arms.items():
        pairs=r["pairs"]; cert=r["cert"]; w=r["winner"]
        assert r["cpu"]>0 and r["wall"]>0 and 0<=r["checks"]<=384
        assert all(r.get(k)==q.get(k) for k in ("jobs","menu","inlet"))
        assert [p for p,h in pairs]==[p for p,h in q["pairs"][:len(pairs)]]
        assert len({q["cert"][p][4] for p,h in pairs})==len(pairs)<=(2 if a==C else 4)
        assert all(q["cert"][p][4]==cert[h][4] for p,h in pairs)
        assert all(z==q["cert"][h]for h,z in cert.items() if h in q["cert"])
        tuned=[h for p,h in pairs]
        any_safe=best(r,tuned)
        init=a==Q or (a==F and not any_safe)
        assert set(cert)==set(tuned+([p for p,h in pairs] if init else []))
        assert w==best(r,cert)
        assert all(z[1]>0 and max(z[2:4])<=80 for z in cert.values() if z[0])
        if r["status"]=="proof":
            proof=r["proof"];assert proof["weighted_tick_demand"]>proof["weighted_tick_capacity"] and not pairs
        else:
            status="ok" if w else "temperature" if pairs else "timing" if r["checks"] else "empty"
            assert r["status"]==status
        if a==F:
            assert len(pairs)==len(q["pairs"]) or (len(pairs)>=2 and any_safe)
            assert all(not best(r,tuned[:i]) for i in range(2,len(pairs)))
        if a==C:
            assert pairs==f["pairs"][:2] and all(z==f["cert"][h] for h,z in cert.items())
            assert pairs==[] or r["slots"]==f["slots"][:len(r["slots"])]
            assert not w or w==f["winner"]
        if a!=Q:assert len(pairs)<=len(r["slots"])<=2*len(pairs)
    assert (len(d.get("repeat",[]))==2)==((M["meta"][t]["pair"]-1)%10==0 or io.subset(d))
    for i,rep in enumerate(d.get("repeat",[]),1):
        assert d["core"]==rep["core"] and list(rep["arms"])==order[i:]+order[:i]
        assert all(rr["cpu"]>0 and rr["wall"]>0 for rr in rep["arms"].values())

def details(t):
    c=M["cases"][t];meta=M["meta"][t]
    return dict(tag=t,group=meta["group"],pair=meta["pair"],classes=len(c["counts"][0]),
                rate=sum(c["counts"][0]),ambient_C=c["ambient_C"],deadline_ms=c["deadline_ms"],
                scenes=len(c["counts"]),counts=json.dumps(c["counts"],separators=(",",":")))

def paired(t,d):
    row=details(t)
    row.update(core=d["core"],order="|".join(d["arms"]),trigger=int(io.subset(d)))
    for a in ARMS:
        r=d["arms"][a]; w=r["winner"]; k=names[a]+"_"; kind,pos=loc(r)
        cr=r["cert"][w] if w else [None]*5
        row.update({k+"status":r["status"],k+"J":rnd(cr[1]) if w else None,k+"cpu_ms":rnd(1000*r["cpu"]),
            k+"peak_C":cr[2],k+"upper_C":cr[3],k+"maps":len(r["pairs"]),k+"evals":len(r["cert"]),
            k+"checks":r["checks"],k+"stage":kind,k+"rank":pos or None,k+"winner":w})
    return row

def reason(d):
    q,f,u=(d['arms'][a] for a in ARMS)
    if u["winner"]:return "C_only_vs_QLDP" if not q["winner"] else "none"
    if f["winner"]:
        k,i=loc(f)
        return ("initial_fallback_" if k=="initial" else "extra_tuned_")+str(i)
    if q["winner"]:return "QLDP_only_full_frequency"
    return "none"

def trace(t,d):
    c=details(t)
    q,f,u=(d["arms"][a] for a in ARMS)
    gap=reason(d)
    out=[]
    for i,(p,h) in enumerate(q["pairs"]):
        row=dict(**c,reason=gap,rank=i+1,initial_hash=p,attempted_C=int(i<len(u["pairs"])))
        for name,r,idx in (("initial",q,0),("full",q,1),("local",f,1)):
            if len(r["pairs"])<=i:continue
            hh=r["pairs"][i][idx]
            z=r["cert"][hh]
            row.update({name+"_"+k:v for k,v in zip(("safe","J","peak_C","upper_C"),z[:4])})
        out.append(row)
    return out


def groups():
    alltags=sorted(M["cases"])
    for g in GROUPS:
        rows=[t for t in alltags if M["meta"][t]["group"]==g]
        yield g,"all","all",rows
        if g=="hot":
            for r in M["rates"]:
                yield g,"load",r,[t for t in rows if detail[t]["rate"]==r]
            for x in M["temps"]:
                tr=[t for t in rows if detail[t]["ambient_C"]==x]
                yield g,"temperature",x,tr
                for r in M["rates"]:
                    sub=[t for t in tr if detail[t]["rate"]==r]
                    assert len(sub)==50 and len({detail[t]["pair"] for t in sub})==50
                    yield g,"cell",str(r)+"@"+str(x),sub
        else:
            for a in ("rate","deadline","scenes","thermal"):
                yield g,"panel",a,[t for t in rows if a in M["meta"][t]["panels"]]
            yield g,"subset","40C",[t for t in rows if detail[t]["ambient_C"]==40]
            yield g,"subset","19-25ms",[t for t in rows if detail[t]["deadline_ms"]<=25]
    yield "original+holdout","all","all",[t for t in alltags if detail[t]["group"]!="hot"]
    yield "pooled","all","all",alltags


def summary(g,axis,level,tags):
    common=[t for t in tags if all(arms[t][a]["winner"] for a in ARMS)]
    assert tags
    for a in ARMS:
        R=[arms[t][a] for t in tags]
        cpu=[r["cpu"]*1000 for r in R]
        stat=Counter(r['status'] for r in R)
        assert len(tags)==sum(stat[k] for k in ("proof","empty","timing","temperature","ok"))
        yield dict(group=g,axis=axis,level=level,method=names[a],n=len(tags),
                   solved=stat['ok'],rate_pct=pct(stat['ok'],len(tags)),common=len(common),
                   common_J=average([val(arms[t][a]) for t in common]),cpu_ms=average(cpu),
                   median_cpu_ms=rnd(median(cpu)),p95_cpu_ms=rnd(sorted(cpu)[math.ceil(.95*len(cpu))-1]),
                   wall_ms=average([r['wall']*1000 for r in R]),
                   dp_wall_ms=average([r["dp"]*1000 for r in R]),thermal_wall_ms=average([r["ct"]*1000 for r in R]),
                   checks=sum(r["checks"] for r in R),mappings=sum(len(r["pairs"]) for r in R),
                   evals=sum(len(r["cert"]) for r in R),
                   proof=stat["proof"],empty=stat["empty"],timing=stat["timing"],temperature=stat["temperature"])


def contrasts(g,axis,level,tags):
    for a,b in [(C,F),(F,Q),(C,Q)]:
        S=[t for t in tags if arms[t][a]["winner"]]
        T=[t for t in tags if arms[t][b]["winner"]]
        shared=sorted(set(S)&set(T))
        da=[100*(val(arms[t][a])/val(arms[t][b])-1) for t in shared]
        cpu=lambda u:[arms[t][u]["cpu"] for t in tags]
        yield dict(group=g,axis=axis,level=level,method=names[a],base=names[b],n=len(tags),
                   lost=len(set(T)-set(S)),gained=len(set(S)-set(T)),paired=len(shared),
                   same_plan=sum(arms[t][a]["winner"]==arms[t][b]["winner"] for t in shared),
                   gap_pct=average(da),max_gap_pct=rnd(max(da)) if da else None,gt1=sum(d>1 for d in da),
                   cpu_saved_pct=decrease(cpu(a),cpu(b)),
                   faster_n=sum(x<y for x,y in zip(cpu(a),cpu(b))),
                   saved_ms=rnd(1000*(fmean(cpu(b))-fmean(cpu(a)))))


def alternatives(g,tags):
    # All counterfactuals use only recorded choices. Never impute timing.
    for name,cap,fb in [("F-QLDP",4,True),("no_initial",4,False),("stop_by_3_no_initial",3,False),
                        ("two_plus_initial",2,True),("C",2,False)]:
        lost=[];changed=0;calls=0;maps=0;ok=0
        for t in tags:
            q,f,u=[arms[t][a] for a in ARMS]
            pairs=f["pairs"][:cap]
            maps+=len(pairs)
            keys={h for p,h in pairs}
            w=best(f,keys)
            if not w and fb:
                init={p for p,h in pairs}
                w=best(q,init)
                keys|=init
            calls+=len(keys)
            if w:
                ok+=1
                changed+=int(w!=f["winner"])
            elif f["winner"]:lost.append(t)
            if name=="F-QLDP":assert w==f["winner"]
            if name=="C":assert w==u["winner"] and len(keys)==len(u["cert"])
        yield dict(group=g,policy=name,source="measured" if name in ("F-QLDP","C") else "log replay",
                   n=len(tags),solved=ok,lost_vs_F=len(lost),lost_tags="|".join(lost),
                   changed_winner=changed,evals=calls,mappings=maps)


def rotated(g,tags):
    for sample,sub in [("every_tenth",[t for t in tags if (detail[t]["pair"]-1)%10==0]),
                       ("branches",[t for t in tags if detail[t]["trigger"]]),
                       ("normal_tenth",[t for t in tags if (detail[t]["pair"]-1)%10==0 and not detail[t]["trigger"]])]:
        if not sub: continue
        assert all(t in times for t in sub)
        for i in (0,1,2,3):
            cpu={a:[(times[t][a][i] if i<3 else median(times[t][a])) for t in sub] for a in ARMS}
            yield dict(group=g,sample=sample,run=i if i<3 else "within_case_median",n=len(sub),
                       q_ms=average(cpu[Q]),f_ms=average(cpu[F]),c_ms=average(cpu[C]),
                       saved_vs_f_pct=decrease(cpu[C],cpu[F]),saved_vs_q_pct=decrease(cpu[C],cpu[Q]))


def bootstrap(g,tags):
    # Pair methods and all levels of a base flow. Sample 50 blocks per stratum.
    buckets=defaultdict(lambda:defaultdict(list))
    for t in tags:
        d=detail[t]
        buckets[d["group"],d["classes"]][d["pair"]].append(t)
    blocks=[]
    for k in sorted(buckets):
        p=buckets[k]
        assert set(p)==set(range(1,51))
        blocks.append([(sum(arms[t][C]["cpu"] for t in p[i]),sum(arms[t][F]["cpu"] for t in p[i]))
                       for i in range(1,51)])
    rng=random.Random(2026122811)
    results=[]
    for i in range(5000):
        x=y=0.
        for b in blocks:
            for l in range(50):
                u,v=b[rng.randrange(50)]
                x+=u;y+=v
        results.append(100*(1-x/y))
    results.sort()
    return dict(group=g,blocks=len(blocks)*50,n=len(tags),draws=5000,
                saved_vs_f_pct=decrease([arms[t][C]["cpu"] for t in tags],[arms[t][F]["cpu"] for t in tags]),
                lo_pct=rnd(results[124]),hi_pct=rnd(results[4874]))


arms={};detail={};times={}
def analyze():
    mismatch=[];profiles=[];paths=[];ids=set()
    for t,d in io.rows():
        assert t not in arms and d["input"] not in ids
        ids.add(d["input"])
        verify(t,d,M["cases"][t])
        arms[t]=d["arms"]
        detail[t]=paired(t,d)
        if "repeat" in d:
            times[t]={a:[1000*r["arms"][a]["cpu"] for r in [d,*d["repeat"]]] for a in ARMS}
        cause=reason(d)
        if cause!="none":
            mismatch.append(dict(reason=cause,**detail[t]))
        if cause!="none" or io.subset(d):
            paths+=trace(t,d)
    assert set(arms)==set(M["cases"]) and len(arms)==4450
    write("paired",[detail[t] for t in sorted(detail)])
    write("discordant",mismatch)
    write("branch_paths",paths)
    for nm,fx in (("summary",summary),("contrasts",contrasts)):
        write(nm,[r for a in groups() for r in fx(*a)])
    write("rotation",[r for g,a,l,ts in groups() if a=="all" for r in rotated(g,ts)])
    write("policies",[r for g,a,l,ts in groups() if a=="all" for r in alternatives(g,ts)])
    write("timing_intervals",[bootstrap(g,ts) for g,a,l,ts in groups() if a=="all"])
    for g,axis,lev,ts in groups():
        if axis!="all":continue
        b=[t for t in ts if detail[t]["trigger"]]
        bymap=Counter(len(arms[t][F]["pairs"]) for t in ts)
        sb=[t for t in b if arms[t][F]["winner"]]
        profiles.append(dict(group=g,n=len(ts),trigger=len(b),rate_pct=pct(len(b),len(ts)),
                            maps0=bymap[0],maps1=bymap[1],maps2=bymap[2],maps3=bymap[3],maps4=bymap[4],
                            tuned3=sum(loc(arms[t][F])==("tuned",3) for t in sb),
                            tuned4=sum(loc(arms[t][F])==("tuned",4) for t in sb),
                            fallback=sum(not best(arms[t][F],[h for p,h in arms[t][F]["pairs"]]) for t in b),
                            initial_wins=sum(loc(arms[t][F])[0]=="initial" for t in sb),failed=len(b)-len(sb)))
    write("branches",profiles)
    print("PASS",len(arms),"triples",len(times),"rotations",Counter(r["reason"] for r in mismatch))


if __name__=="__main__":
    analyze()

"""One-factor controls on the published lazy product, at its registered budgets."""
import gzip, inspect, json
from functools import partial
from unittest.mock import patch
from experiment import CFG, HERE, PROJECT, OUT, formal, np, save, x

def reduced(original, energy_count, load_count, count, g, d, analytic, bounds=None):
    """The winners of shorter lists are contained in the default lists at each capacity."""
    n = np.asarray(count)
    result = set()
    for cap in x.CAP:
        with patch.object(x, "CAP", [cap]):
            candidates = original(count, g, d, analytic, bounds)
        costs = {}
        for q in candidates:
            dla = np.asarray(q)
            gpu = n - dla
            load = max(gpu @ x.px.dur[:,g], dla @ x.px.dur[:,d])
            # Preserve the arithmetical order of the frozen tie breaker.
            e = gpu[0]*x.px.inc[0,g]+gpu[1]*x.px.inc[1,g]+dla[0]*x.px.inc[0,d]+dla[1]*x.px.inc[1,d]
            costs[q] = (e, load)
        result.update(sorted(costs,key=lambda q:(*costs[q], *q))[:energy_count])
        result.update(sorted(costs,key=lambda q:(*reversed(costs[q]), *q))[:load_count])
    return result

def test(case, arm, archived):
    frozen=archived["methods"]["Proposed"]
    if arm.startswith("Map") and arm!="Map6" or arm=="Default":
        maps=4 if arm=="Default" else int(arm[3:])
        nominations=frozen["seeds_for_joint"][:maps]
        events=[e for e in frozen["events"] if e["stage"]=="construct" or e["origin"] in nominations]
        certs={e["id"]:archived["certificates"][e["id"]] for e in events}
        win=min((k for k,v in certs.items() if v["safe"]),key=lambda k:(certs[k]["J"],k),default=None)
        if arm=="Default":
            assert win==frozen["winner"]
        return dict(arm=arm,case=case,jobs_hash=archived["jobs_hash"],winner=win,certificate=certs.get(win),
                    certificates=certs,events=events,nominations=nominations,source="published_prefix")
    formal.menu.cache_clear()
    e,l={"Q11":(1,1),"Q21":(2,1)}.get(arm,(3,2))
    keep={"Path1":1,"Path5":5}.get(arm,3)
    quota=x.quotas if (e,l)==(3,2) else partial(reduced,x.quotas,e,l)
    solver=formal.solve_case
    if arm=="Map6":
        source=inspect.getsource(solver)
        assert source.count("len(used)==4")==1
        ns=dict(solver.__globals__)
        exec(compile(source.replace("len(used)==4","len(used)==6"),inspect.getfile(solver),"exec"),ns)
        solver=ns["solve_case"]
    with patch.object(x,"quotas",quota),patch.dict(x.REG,menu_per_pair=keep):
        r=solver(case,("Proposed",),partial(formal.menu,deadline_bounds=True))
    m=r["methods"]["Proposed"]
    assert r["jobs_hash"]==archived["jobs_hash"] and np.allclose(r["initial_rise_K"],archived["initial_rise_K"])
    assert m["certs"]<=24 and not m["timeout"]
    k=m["winner"]
    return dict(arm=arm,case=case,jobs_hash=r["jobs_hash"],winner=k,certificate=r["certificates"].get(k),
                certificates=r["certificates"],events=m["events"],nominations=m["seeds_for_joint"],
                plan=r["plans"].get(k),source="rerun")


if __name__=="__main__":
    for name in ("ratio_3","ratio_4","ratio_8","hot_8"):
        archived=json.loads(gzip.decompress((PROJECT/f"multiscene/results/{name}.json.gz").read_bytes()))
        for arm in ("Default","Q11","Q21","Path1","Path5","Map1","Map2","Map6"):
            path=OUT/f"official_{name}_{arm}.json.gz"
            if not path.exists():
                r=test(archived["case"],arm,archived)
                save(path,r)
                print(name,arm,r["certificate"]["J"] if r["winner"] else None,flush=True)

"""One-factor changes to the X1 research copy; no writes to the frozen solver."""
import argparse
import inspect
from functools import partial
from run import archive, write, trace
from transfer import CFG, HERE, Study, formal, x, np

ARMS={"Q11":(1,1,3,4),"Q21":(2,1,3,4),"Path1":(3,2,1,4),"Path5":(3,2,5,4),
      "Map1":(3,2,3,1),"Map2":(3,2,3,2),"Map6":(3,2,3,6)}
def substitute(fn,old,new):
    source=inspect.getsource(fn)
    assert source.count(old)==1
    ns=dict(fn.__globals__)
    exec(compile(source.replace(old,new),inspect.getfile(fn),"exec"),ns)
    return ns[fn.__name__]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("case",choices=CFG["primary"]+CFG["validation"]+CFG["targeted_followup"]["cases"])
    ap.add_argument("--arms",nargs="+",choices=ARMS,default=list(ARMS))
    args=ap.parse_args()
    ref=archive(args.case)
    case=ref["case"]
    if args.case not in CFG["primary"]:
        study=Study(case)
        key=ref["methods"]["Proposed"]["winner"]
        plan=np.asarray(ref["plans"][key])
        assert study.certificate(plan)==key and study.j.shape[0]==len(ref["jobs"])
        write(HERE/"runs"/args.case/"X1.json.gz",dict(case=case,entry=study.entry,initial=study.ini,
              jobs_hash=ref["jobs_hash"],H=study.H,physics=study.plant.info,current=key,
              certificate=study.cert_cache[key][0],trace=trace(study,plan)))
    original=x.quotas
    for arm in args.arms:
        e,l,path,maps=ARMS[arm]
        solver=formal.solve_case
        if (e,l)!=(3,2):
            x.quotas=substitute(original,"np.lexsort((Y,X,L,E))[:3],*np.lexsort((Y,X,E,L))[:2]",
                                        f"np.lexsort((Y,X,L,E))[:{e}],*np.lexsort((Y,X,E,L))[:{l}]")
        else:x.quotas=original
        x.REG["menu_per_pair"]=path
        formal.menu.cache_clear()
        if maps in (1,2):
            # Deduped joint events absent from this prefix cannot improve upon the included seed.
            m=ref["methods"]["Proposed"]
            seeds=[v for v in m["events"] if v["stage"]=="construct"]
            selected=m["seeds_for_joint"][:maps]
            ids=[v["id"] for v in seeds]+[v["id"] for v in m["events"] if v["stage"]=="joint" and v["origin"] in selected]
            certs={k:ref["certificates"][k] for k in ids}
            winner=min((k for k in ids if certs[k]["safe"]),key=lambda k:(certs[k]["J"],k),default=None)
            data=dict(case=args.case,arm=arm,jobs_hash=ref["jobs_hash"],winner=winner,certificates=certs,
                      evidence="prefix_of_frozen_events",seeds=[v["id"] for v in seeds])
        else:
            if maps!=4:solver=substitute(solver,"len(used)==4","len(used)=="+str(maps))
            r=solver(case,("Proposed",),partial(formal.menu,deadline_bounds=True))
            assert r["jobs_hash"]==ref["jobs_hash"] and np.array_equal(r["entry"],ref["entry"])
            m=r["methods"]["Proposed"]
            winner=m["winner"]
            data=dict(case=args.case,arm=arm,jobs_hash=r["jobs_hash"],winner=winner,
                      certificates=r["certificates"],events=m["events"],evidence="rerun",
                      seeds=[v["id"] for v in m["events"] if v["stage"]=="construct"],
                      plan=r["plans"].get(winner))
        assert len(data["certificates"])<=24
        write(HERE/"x1_runs"/args.case/(arm+".json.gz"),data)
        print(args.case,arm,data["certificates"][winner]["J"] if winner else None,flush=True)

if __name__=="__main__":main()

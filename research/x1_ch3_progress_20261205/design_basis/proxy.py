"""Measure proxy error on the first 96 legal recipes of each registered input."""
from itertools import islice
import sys

from runner import PROJECT, study


def run(tag):
    from synthesis.worker import algorithm, formal, x, np
    from unittest.mock import patch
    from mapspace.search import matrix
    from multirank import rank_scenes
    from scipy.stats import spearmanr
    import evaluate

    rows=[]
    def audit(c,*args,**kwargs):
        plant,entry,ini,history,j,H=formal.setup(c)
        width=c["scene_s"]*10000
        sections=np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(c["counts"]))))
        menu=kwargs.get("menu_builder") or (args[1] if len(args)>1 else formal.menu)
        menus=[menu(tuple(n),c["deadline_ms"]*10,c["tail_ms"]*10,True,c["plant"].split("-")[-1]) for n in c["counts"]]
        modes=[{q:x.assignment(js,x.release_index(js),q) for q in ms} for js,ms in zip(sections,menus)]
        start=np.r_[ini,1.,0.]
        rank,_=rank_scenes(menus,plant,ini,c["scene_s"],"Proposed")
        local={q:float((matrix(plant,*evaluate.average(q),c["scene_s"])@start)[9]) for ms in menus for q in ms}
        seen=set()
        if 1<len(set(map(tuple,c["counts"])))<len(c["counts"]):
            from compact.search import ForecastSearch
            chosen,_=ForecastSearch(first_window=True).map_candidates(
                menus,modes,j,H,entry,plant,ini,c,96,float("inf"))
            mats={q:matrix(plant,*evaluate.average(q),c["scene_s"]) for ms in menus for q in ms}
            def estimate_for(path):
                z=start.copy()
                for menu,k in zip(menus,path):z=mats[menu[k]]@z
                return (float(z[9]),*path)
            candidates=(estimate_for(v["path"]) for v in chosen)
        else:
            candidates=islice(rank,1536)
        for i,(estimate,*path) in enumerate(candidates,1):
            recipes=[m[k] for m,k in zip(menus,path)]
            mode=np.concatenate([m[q] for m,q in zip(modes,recipes)])
            key=mode.tobytes()
            if key in seen:
                continue
            seen.add(key)
            p,ok=x.cm.replay(j,mode,H,entry)
            if not ok:
                continue
            cert,_=x.cm.evaluate(c["plant"],x.cm.ledger(j,p,H,entry),ini)
            rows.append(dict(tag=tag,rank_checked=i,proxy_J=estimate,independent_scene_J=sum(local[q] for q in recipes),
                             certified_J=cert["J"],safe=cert["safe"],peak_C=cert["peak"],winner=x.schedule_hash(p),
                             mapping=x.hashlib.sha256((mode>=8).tobytes()).hexdigest()))
            if len(rows)==96:
                break
        return dict(methods={},plans={},case=c,history=history,jobs=j,jobs_hash=x.schedule_hash(j))
    with patch.object(formal,"solve_case",audit):
        next(algorithm.records([study.condition(tag)],map_rule="MixedPrefix"))
    assert rows
    y=np.array([r["certified_J"] for r in rows])
    out=[]
    for key in ("proxy_J","independent_scene_J"):
        pred=np.array([r[key] for r in rows]); top=min(5,len(y))
        out.append(dict(tag=tag,metric=key,n=len(y),mappings=len({r["mapping"] for r in rows}),
             bias_J=float(np.mean(pred-y)),mae_J=float(np.mean(abs(pred-y))),mape_pct=float(100*np.mean(abs(pred/y-1))),
             spearman=float(spearmanr(pred,y).statistic),top5_overlap=len(set(np.argsort(pred)[:top])&set(np.argsort(y)[:top])),
             true_best_regret_J=float(y[np.argmin(pred)]-y.min())))
    return rows,out


if __name__=="__main__":
    import json
    a,b=run(sys.argv[1])
    print(json.dumps([a,b],allow_nan=False))

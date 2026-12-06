"""Isolated one-factor experiments for the published MixedPrefix algorithm."""
import gzip
import inspect
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from textwrap import dedent
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "compact")]
import study

OUT = HERE / "raw"
G = (10000, 9800, 9500, 9000, 8500)
TWO = ("D1_25", "ratio6_new")
FOUR = ("same_flow_22", "four_mix_8")
HEAT = "PHHI@49.6"
SCREEN = (TWO[0], FOUR[1])
MATRIX = {f"Drop{b}": SCREEN for b in G}
MATRIX.update({
    "CapacityEnds": SCREEN, "CapacityUniform": SCREEN, "CapacityTight": SCREEN,
    "EnergyOnly": (*SCREEN, TWO[1]), "LoadOnly": (*SCREEN, TWO[1]), "Quota11": (TWO[0], TWO[1]),
    "PhaseZero": SCREEN, "PhaseAligned": SCREEN, "PhaseQuarter": SCREEN, "Template2s": (TWO[0], "four_mix_4"),
    "Integer": (TWO[0], FOUR[0]), "ForceMap": (TWO[0], HEAT, FOUR[0]),
    "Pool32": (TWO[0], HEAT, FOUR[0]), "Pool64": (TWO[0], FOUR[0]), "Pool256": (TWO[0], FOUR[0]),
    "Check384": (TWO[0], HEAT, FOUR[1]), "Check768": (TWO[0], FOUR[1]), "Check3072": (TWO[0], FOUR[1]),
    "Seed8": (*SCREEN, HEAT), "Seed12": (*SCREEN, HEAT), "Seed32": (*SCREEN, HEAT),
    "SlackFull": (*SCREEN, HEAT), "SlackHalf": (*SCREEN, HEAT), "SlackZero": (*SCREEN, HEAT),
    "NPUFirst": (*SCREEN, HEAT), "Alternate2": (*SCREEN, HEAT), "Repeat2": (*SCREEN, HEAT),
    "Grid2": (*SCREEN, HEAT), "Grid5": (*SCREEN, HEAT), "Grid10": (*SCREEN, HEAT),
    "HotEnergy": (HEAT, "alternate_8@52.9"), "HotMixedOne": (*SCREEN, HEAT, "PHLI@48.4", "PHHI@49.65"),
})
HOLDOUT = {"Drop9800": ("two_shift7","four_shift7","PHLI@48.32","D2_25"),
           "Seed8": ("two_shift7","four_shift7","PHLI@48.32","D2_25")}
MIXED_SCREEN=("PHHI@50.2","PHLI@48.6","D1_25@72.5")
MIXED_HOLDOUT=("D2_25@73.2","two_shift7@72.2","two_shift7@73")
MIXED_HEAT=(*MIXED_SCREEN,*MIXED_HOLDOUT)
MIXED_REGRESSION=("hot_4","hot_8","PHHI@50","PHHW@73")
MATRIX["Default"]=MIXED_HEAT
MATRIX["HotMixedOne"]+=(*MIXED_HEAT,*MIXED_REGRESSION)
GRIDS = {"CapacityEnds": (10000,8500), "CapacityUniform": (10000,9625,9250,8875,8500),
         "CapacityTight": (10000,9900,9750,9500,9250)}


def source_variant(fn, substitutions, **symbols):
    """Reuse exact published bodies with a deliberately small, checked edit surface."""
    body = dedent(inspect.getsource(fn)).removeprefix("@njit\n")
    namespace = dict(fn.__globals__, **symbols)
    for original, replacement in substitutions:
        if original not in body:
            raise ValueError(f"Missing edit in {fn.__name__}: {original!r}")
        body = body.replace(original, replacement)
    exec(compile(body, inspect.getfile(fn), "exec"), namespace)
    return namespace[fn.__name__]


def configure(arm, ctx):
    from synthesis.worker import formal, x
    from compact import search
    from mapspace.search import MapSearch
    from mapping_diversity import policy

    def apply(obj, key, value):
        ctx.enter_context(patch.object(obj, key, value))

    def replace_solver(changes):
        original=formal.solve_case
        def solve(*args,**kwargs):
            return source_variant(original,changes)(*args,**kwargs)
        apply(formal,"solve_case",solve)

    if arm.startswith("Drop") or arm in GRIDS:
        grid = GRIDS[arm] if arm in GRIDS else tuple(v for v in G if v != int(arm[4:]))
        apply(x, "CAP", grid)
    elif arm in ("EnergyOnly","LoadOnly","Quota11","Integer"):
        from quota import controls
        controls(arm, apply, source_variant)
    elif arm.startswith(("Phase","Template")):
        from quota import templates
        templates(arm, apply, source_variant)
    elif arm == "RecipeOnly":
        apply(search,"compact_policy",lambda counts:(search.RecipeRepresentatives,{"route":"recipe_representatives"}))
    elif arm == "ForceMap":
        apply(search,"compact_policy",lambda counts:(search.ForecastSearch(first_window=True),{"route":"direct"}))
    elif arm.startswith(("Pool","Check")):
        scans = int(arm[5:]) if arm.startswith("Check") else 1536
        pool = int(arm[4:]) if arm.startswith("Pool") else 128
        screen=source_variant(policy.screen,[("1536",str(scans)),("==128",f"=={pool}")])
        apply(search.RecipeRepresentatives,"screen",staticmethod(screen))
        apply(MapSearch,"map_candidates",source_variant(MapSearch.map_candidates,[("attempts>=1536",f"attempts>={scans}")]))
    elif arm.startswith("Seed"):
        limit=int(arm[4:])
        func=formal.solve_case
        def run(*args, **kwargs):
            return func(*args, seed_limit=limit, **kwargs)
        apply(formal,"solve_case",run)
    elif arm.startswith("Slack"):
        body={"SlackFull":"1.","SlackHalf":".5","SlackZero":"0."}[arm]
        fn=source_variant(policy.potential,[("freedom*np.maximum",body+"*np.maximum")])
        for cls in (search.RecipeRepresentatives,search.ForecastSearch):
            apply(cls,"potential",staticmethod(fn))
    elif arm=="Repeat2":
        old='z=x.retime(j,p,H,entry,L,tr)'
        new=old+"""
                        zL=x.cm.ledger(j,z,H,entry)
                        first,ztrace=x.cm.evaluate(case["plant"],zL,ini)
                        zz=x.retime(j,z,H,entry,zL,ztrace*plant.beta if frozen[1] else None)
                        second,_=x.cm.evaluate(case["plant"],x.cm.ledger(j,zz,H,entry),ini)
                        if (not first["safe"] and second["safe"]) or (first["safe"]==second["safe"] and second["J"]<first["J"]):
                            z=zz"""
        replace_solver([(old,new)])
    elif arm.startswith(("Grid","NPU","Alternate")):
        from fine import retiming
        replacement=None
        def run(*args,**kwargs):
            nonlocal replacement
            if replacement is None:
                replacement=retiming(arm, source_variant)
            return replacement(*args,**kwargs)
        apply(x,"retime",run)
    elif arm in ("HotEnergy","HotMixedOne"):
        mixed = '''if safe:
                    hot = sorted((k for k in seen if not seen[k]["safe"]),
                                 key=lambda k:(seen[k]["peak"],seen[k]["J"],k))
                    if hot:
                        distinct = [k for k in ordered if seen[k]["mapping"]!=seen[hot[0]]["mapping"]]
                        first = list(dict.fromkeys(seen[k]["mapping"] for k in distinct))[:3]
                        front = [next(k for k in distinct if seen[k]["mapping"]==m) for m in first]
                        ordered = front + [hot[0]] + ordered
                '''
        changes=[('seen[k]["peak"],seen[k]["J"],k','seen[k]["J"],seen[k]["peak"],k')] if arm=="HotEnergy" else [("nomination_time=time.perf_counter()-nomination_start",mixed+"nomination_time=time.perf_counter()-nomination_start")]
        replace_solver(changes)
    elif arm != "Default":
        raise ValueError(arm)


def evaluate_case(arm, tag):
    from synthesis.worker import algorithm, x
    case = study.condition(tag)
    with ExitStack() as ctx:
        configure(arm,ctx)
        started=perf_counter()
        r=next(algorithm.records([case],map_rule="MixedPrefix"))
        elapsed=perf_counter()-started
        v=algorithm.delivery(r)
        stats=r["methods"].get("Proposed",{})
        cert=v["certificate"] or {}
        winner=v["winner"]
        checks=stats.get("screen_attempts",stats.get("attempts",0))
        certs=r["certificates"]
        events=stats.get("events",[])
        seeds=[e["id"] for e in events if e["stage"]=="construct"]
        picks=stats.get("seeds_for_joint",[])
        maxseeds=int(arm[4:]) if arm.startswith("Seed") else 20
        assert checks <= (int(arm[5:]) if arm.startswith("Check") else 1536)
        assert len(certs)<=maxseeds+4 and len(seeds)<=maxseeds and len(picks)<=4 and not stats.get("timeout")
        series=[(k,certs[k]["J"],certs[k]["safe"],certs[k]["peak"],certs[k]["upper"]) for k in seeds]
        assert winner==min((k for k in certs if certs[k]["safe"]),key=lambda k:(certs[k]["J"],k),default=None)
        if winner:
            assert x.schedule_hash(v["plan"])==winner and cert["upper"]<=case["limit_C"]+1e-7
        return dict(arm=arm,tag=tag,case=case,status=v["status"],jobs_hash=r["jobs_hash"],winner=winner,
                   J=cert.get("J"),peak_C=cert.get("peak"),upper_C=cert.get("upper"),wall_s=elapsed,stages=stats.get("stage_s",{}),
                   first_safe_s=stats["first_safe_clock"]-started if stats.get("first_safe_clock") else None,
                   route=stats.get("route"),checks=checks,seeds=len(seeds),certificates=len(certs),
                   distinct_maps=len({certs[k]["mapping"] for k in seeds}), nominations=len(picks), recovery=stats.get("hot_recovery",False),
                   seed_metrics=series,picks=picks,joint=[(k,certs[k]["J"],certs[k]["safe"]) for k in stats.get("joint_results",[])],
                   schedule=v["plan"].tolist() if winner else None)


def run(arm, tag):
    path=OUT/f"{arm}_{tag}.json.gz"
    if path.exists():
        return
    data=evaluate_case(arm,tag)
    tmp=path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(data,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    tmp.replace(path)
    print(arm,tag,data["status"],data["J"],flush=True)


def batch(groups):
    jobs=[(a,t) for a, tags in groups.items() for t in tags]
    def invoke(job):
        a,t=job
        if (OUT/f"{a}_{t}.json.gz").exists():
            return
        subprocess.run([sys.executable,"-X","utf8",__file__,a,t],check=True)
    failures=[]
    with ThreadPoolExecutor(4) as pool:
        futures=[pool.submit(invoke,j) for j in jobs]
        for j,f in zip(jobs,futures):
            try:
                f.result()
            except Exception as error:
                failures.append((j,str(error)))
    if failures:
        raise RuntimeError(failures)


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    if len(sys.argv)==3:
        run(*sys.argv[1:])
    elif sys.argv[1:] == ["holdout"]:
        batch(HOLDOUT)
    elif len(sys.argv)==2 and sys.argv[1]!="all":
        arm=sys.argv[1]
        batch({arm:MATRIX[arm]})
    else:
        batch(MATRIX)

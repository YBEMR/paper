"""Parameter-only controls on the frozen MixedPrefix search."""
from collections import defaultdict
from contextlib import ExitStack
import csv
from functools import partial
import gzip
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path[:0]=[str(PROJECT/"design_basis"),str(PROJECT/"compact"),str(PROJECT)]
from runner import source_variant, study

OUT=HERE/"raw"
GRID=(10000,9800,9500,9000,8500)
DEFAULT={"quota":[3,2],"capacity":GRID,"pool":128,"seeds":20,"checks":1536,"slack":None}
OPTIONS={
    "Default":{}, "Quota11":{"quota":[1,1]}, "Pool64":{"pool":64}, "Seed12":{"seeds":12},
    "Check384":{"checks":384}, "Check768":{"checks":768},
    "SlackHalf":{"slack":.5}, "SlackFull":{"slack":1.}, "SlackQuarter":{"slack":.25},
    **{f"Drop{b}":{"capacity":tuple(v for v in GRID if b!=v)} for b in (10000,9500,8500)}
}
SCHEDULE={
    "Quota11":("D1_25","ratio6_new","PHHI@49.6","D2_25","PLHI@48.67","PHLI@48.32","hot_8","two_shift7","PMMI"),
    "Pool64":("D1_25","same_flow_22","same_flow_19","D2_25","PHHI@49.6","PHLI@48.32","balanced_hot","PHHW@73","heavy_8"),
    "Seed12":("D1_25","four_mix_8","PHHI@49.6","same_flow_19","D2_25","PHLI@48.32","alternate_8@52.9","ratio6_new","two_shift7","four_shift7","hot_8"),
    "Check384":("D1_25","four_mix_8","PHHI@49.6","D2_25","PHLI@48.32","same_flow_19","hot_8","ratio6_new","four_shift7"),
    "Check768":("D1_25","four_mix_8","D2_25","PHLI@48.32","same_flow_19","hot_8","ratio6_new","four_shift7","PHHW@73"),
}
for b in (10000,9500,8500):
    SCHEDULE[f"Drop{b}"]=("D1_25","four_mix_8","VN10","S2_4","PMMI","D2_25","PHLI@48.32","same_flow_19","two_shift7","four_shift7","hot_8")

RANK_CASES=("D1_25","D2_25","PMMI","PHHI@49.6","PHLI@48.32","PHHI@50","PHHW@73",
            "ratio6_new","same_flow_19","same_flow_22","four_mix_8","hot_8","four_shift7","balanced_hot_dla_high")
for arm in ("Default","SlackQuarter","SlackHalf","SlackFull"):
    SCHEDULE[arm]=RANK_CASES

OLD={}
for r in study.table("design_basis/factors.csv"):
    if r["source"].startswith("raw/"):
        OLD[r["factor"],r["tag"]]=r["source"]


def spec(arm):
    values=OPTIONS[arm] if arm in OPTIONS else json.loads((HERE/"combinations.json").read_bytes())[arm]
    return {**DEFAULT,**values}


def configure(cfg, ctx, tracing):
    from synthesis.worker import formal,x
    from compact import search
    from mapspace.search import MapSearch
    from mapping_diversity import policy
    def apply(obj,key,val):
        ctx.enter_context(patch.object(obj,key,val))
    if tuple(cfg["capacity"])!=GRID:
        apply(x,"CAP",tuple(cfg["capacity"]))
    if cfg["quota"]!=DEFAULT["quota"]:
        assert cfg["quota"]==[1,1]
        body="selected=(energy_order[0],load_order[0]) if endpoints else (*energy_order[:3],*load_order[:2])"
        apply(x,"quotas",source_variant(x.quotas,[(body,"selected=(energy_order[0],load_order[0])")]))
    if (cfg["pool"],cfg["checks"])!=(128,1536):
        screen=source_variant(policy.screen,[("1536",str(cfg["checks"])),("==128",f"=={cfg['pool']}")])
        apply(search.RecipeRepresentatives,"screen",staticmethod(screen))
        apply(MapSearch,"map_candidates",source_variant(MapSearch.map_candidates,[("attempts>=1536",f"attempts>={cfg['checks']}")]))
    if cfg["seeds"]!=20:
        original=formal.solve_case
        apply(formal,"solve_case",partial(original,seed_limit=cfg["seeds"]))
    if cfg["slack"] is not None or tracing is not None:
        original=policy.potential
        alternatives={}
        if tracing is not None:
            for a in ("SlackQuarter","SlackHalf","SlackFull"):
                alpha=OPTIONS[a]["slack"]
                alternatives[a]=source_variant(policy.potential,[("freedom*np.maximum",f"{alpha}*np.maximum")])
        if cfg["slack"] is not None:
            original=source_variant(original,[("freedom*np.maximum",f"{cfg['slack']}*np.maximum")])
        def score(j,plan,ticks,segments,thermal,profile):
            credit=original(j,plan,ticks,segments,thermal,profile)
            if tracing is not None:
                key=x.schedule_hash(plan)
                tracing[key]={"credit":credit,**{a:fn(j,plan,ticks,segments,thermal,profile)
                                                 for a,fn in alternatives.items()}}
            return credit
        for cls in (search.RecipeRepresentatives,search.ForecastSearch):
            apply(cls,"potential",staticmethod(score))


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def save(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(data,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    tmp.replace(path)


def receipt(arm,tag):
    return OUT/f"{arm}_{tag}.json.gz"


def process(arm,tags,*,trace=False,timing=False):
    from synthesis.worker import algorithm,x
    cfg=spec(arm)
    cases=[study.condition(t) for t in tags]
    scored={} if trace else None
    with ExitStack() as ctx:
        configure(cfg,ctx,scored)
        now=perf_counter()
        for tag,r in zip(tags,algorithm.records(cases,map_rule="MixedPrefix")):
            wall=perf_counter()-now
            v=algorithm.delivery(r)
            m=r["methods"].get("Proposed",{})
            cs=r["certificates"]
            win=v["winner"]
            cert=cs.get(win,{})
            legal=[e["id"] for e in m.get("events",[]) if e["stage"]=="construct"]
            attempts=m.get("screen_attempts",m.get("attempts",0))
            picks=m.get("seeds_for_joint",[])
            assert attempts<=cfg["checks"] and len(legal)<=cfg["seeds"] and len(picks)<=4 and len(cs)<=cfg["seeds"]+4
            assert not m.get("timeout")
            assert win==min((k for k,vv in cs.items() if vv["safe"]),key=lambda k:(cs[k]["J"],k),default=None)
            if win:
                assert x.schedule_hash(v["plan"])==win and cert["upper"]<=r["case"]["limit_C"]+1e-7
            row=dict(arm=arm,tag=tag,config=cfg,case=r["case"],jobs_hash=r["jobs_hash"],winner=win,status=v["status"],
                J=cert.get("J"),upper_C=cert.get("upper"),peak_C=cert.get("peak"),attempts=attempts,seeds=len(legal),
                maps=len({cs[k]["mapping"] for k in legal}),certificates=len(cs),picks=picks,wall_s=wall,
                first_safe_s=m["first_safe_clock"]-now if m.get("first_safe_clock") else None,stages=m.get("stage_s",{}),
                route=m.get("route"),hot=m.get("hot_recovery",False))
            if trace:
                safe=[k for k in legal if cs[k]["safe"]]
                assert set(scored)==set(safe)
                row["ranking"]=[dict(id=k,mapping=cs[k]["mapping"],J=cs[k]["J"],credit=scored[k]["credit"],alternative={a:z for a,z in scored[k].items() if a!="credit"})
                    for k in sorted(safe,key=lambda k:(cs[k]["J"]-scored[k]["credit"],k))]
                row["seed_ids"]=legal
                scored.clear()
            if timing:
                return row
            save(receipt(arm,tag),row)
            print(arm,tag,row["status"],row["J"],flush=True)
            now=perf_counter()


def batch(plans,*,trace=False,reuse=True):
    pending=defaultdict(list)
    for arm,tags in plans.items():
        for tag in dict.fromkeys(tags):
            f=receipt(arm,tag)
            if f.exists() or (reuse and not trace and (arm,tag) in OLD):
                continue
            c=study.condition(tag)
            profile=(len(c["counts"][0]),c.get("profile",c["plant"].split("-")[-1]))
            pending[arm,profile,c["limit_C"]].append(tag)
    groups=[(arm,tags[i:i+8]) for (arm,*_),tags in pending.items() for i in range(0,len(tags),8)]
    def launch(job):
        arm,tags=job
        subprocess.run([sys.executable,"-X","utf8",__file__,"trace" if trace else "worker",arm,*tags],check=True)
    with ThreadPoolExecutor(4) as p:
        list(p.map(launch,groups))


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    if len(sys.argv)>1 and sys.argv[1] in ("worker","trace"):
        process(sys.argv[2],sys.argv[3:],trace=sys.argv[1]=="trace")
    elif sys.argv[1:]==["rank"]:
        batch({"Default":RANK_CASES},trace=True,reuse=False)
        pending={}
        for arm in ("SlackQuarter","SlackHalf","SlackFull"):
            pending[arm]=[]
            for tag in RANK_CASES:
                base=read(receipt("Default",tag))
                v=sorted((dict(r,credit=r["alternative"][arm]) for r in base["ranking"]),
                         key=lambda r:(r["J"]-r["credit"],r["id"]))
                seen=set();picks=[]
                for r in v:
                    if r["mapping"] in seen:continue
                    seen.add(r["mapping"]);picks.append(r["id"])
                    if len(picks)==4:break
                if v and set(picks)!=set(base["picks"]):
                    pending[arm].append(tag)
                else:
                    row=dict(base,arm=arm,config=spec(arm),ranking=v,picks=picks or base["picks"],
                             wall_s=None,first_safe_s=None,stages={},reused="nomination_set")
                    save(receipt(arm,tag),row)
        batch(pending,trace=True,reuse=False)
    else:
        batch({k:v for k,v in SCHEDULE.items() if k not in ("Default","SlackQuarter","SlackHalf","SlackFull")})

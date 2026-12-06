"""Validate frozen settings, archive joins and the tracked-file seal."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
ROOT=PROJECT.parents[1]

CODE=(
    "final_algorithm/algorithm.py","final_algorithm/frozen_profile.json","compact/search.py","compact/solve.py",
    "confirmation/solve.py","formal_energy/formal.py","mapspace/search.py","mapping_diversity/policy.py",
    "synthesis/routing.py","integrated_evaluation/registration.json","integrated_evaluation/platform_x1.py",
    "four_task_tight/four.py","four_task_tight/platform_four.py","comprehensive/experiment.py","formal_energy/limits.py",
    "X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic/joint_plant.py",
    "X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic/profile_x1.py",
    "X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic/common.py",
    "X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic/retime.py",
)
REFERENCE=(
    "compact/MATH_zh.md","confirmation/REPORT_zh.md","confirmation/final_config.json",
    "confirmation/check384_regression.csv","confirmation/check768_regression.csv","confirmation/ranking.csv",
    "confirmation/screen.csv","confirmation/diagnosis.csv","confirmation/timing.csv",
    "release/conditions.csv","release/baseline_pairs.csv","release/random_seeds.csv","release/REPORT_zh.md",
    "synthesis/budget_checks.csv","comprehensive/evidence.json.gz","deadline_quota/REPORT_zh.md",
    "design_basis/REPORT_zh.md","compact/REPORT_zh.md",
)


def csv_rows(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def read_json(path):
    return json.loads(path.read_bytes())


def check():
    profile=read_json(PROJECT/"final_algorithm/frozen_profile.json")
    confirmed=read_json(PROJECT/"confirmation/final_config.json")["configuration"]
    limits=read_json(PROJECT/"integrated_evaluation/registration.json")
    assert profile["capacities_ticks"]==confirmed["capacity"]==limits["capacities_ticks"]
    assert profile["max_checks"]==confirmed["checks"]==384 and profile["reference_checks"]==1536
    assert profile["max_legal_recipe_pool"]==confirmed["pool"]==128
    assert profile["two_class_quota_keep"]==confirmed["quota"]==[3,2] and confirmed["slack"] is None
    assert profile["recipes_per_clock_pair"]==limits["menu_per_pair"]==3
    assert profile["max_construct_seeds"]==confirmed["seeds"]==20
    assert profile["max_joint_mappings"]==4 and profile["max_distinct_certificates"]==24
    assert profile["tick_ms"]==.1 and profile["power_reference_C"]==35 and profile["search_limit_s"]==600

    sys.path.insert(0,str(PROJECT))
    sys.path.insert(0,str(PROJECT/"formal_energy"))
    from final_algorithm import algorithm
    from compact.search import candidates
    from mapspace.search import MapSearch
    from mapping_diversity import policy
    assert algorithm.OFFICIAL_RULE==profile["map_rule"] and MapSearch.max_checks==1536
    # A legal-pool screen must respect the configured cap even if every replay rejects.
    def reject(*_):
        return None,False
    for rule,cap in ((profile["map_rule"],384),(profile["reference_map_rule"],1536)):
        implementation,_=candidates(rule,None,[(3,3),(4,4),(3,3)])
        assert implementation.max_checks==cap
        implementation,_=candidates(rule,None,[(3,3),(4,4)])
        import numpy as np
        path=((0,i,0) for i in range(1600))
        menus=[tuple(range(1600)),(0,)]
        modes=[{i:np.array([i]) for i in range(1600)},{0:np.array([0])}]
        got,checks=implementation.screen(path,menus,modes,None,None,None,reject)
        assert not got and checks==cap

    rows=csv_rows(HERE/"conditions.csv")
    lookup={r["tag"]:r for r in rows}
    assert len(lookup)==127
    assert sum(r["status"]=="safe" and r["panel"]=="formal" for r in rows)==85
    assert sum(r["status"]=="safe" and r["panel"]=="thermal" for r in rows)==12
    for r in rows:
        assert r["profile_rule"]==profile["map_rule"] and bool(r["J"])==(r["status"]=="safe")
        if r["J"]:
            assert float(r["upper_C"])<=float(r["limit_C"])+1e-7
        if r["screen_checks"]:
            assert int(r["screen_checks"])<=384

    pairs=csv_rows(HERE/"baseline_pairs.csv")
    random=csv_rows(HERE/"random_seeds.csv")
    effort=csv_rows(HERE/"baseline_budget_audit.csv")
    assert (len(pairs),len(random),len(effort))==(631,57,669)
    for r in pairs+random:
        v=lookup[r["tag"]]
        assert all(r[k]==v[k] for k in ("jobs_hash","J","status","winner"))
        if r["saving_pct"]:
            assert abs(float(r["saving_pct"])-100*(1-float(r["J"])/float(r["baseline_J"])))<1e-9
    random_groups=defaultdict(list)
    for r in random:
        random_groups[r["tag"]].append(r)
    for r in pairs:
        if r["arm"]!="Random median":continue
        group=random_groups[r["tag"]]
        assert {int(v["seed"]) for v in group}=={17,29,43} and len(group)==3
        assert float(r["baseline_J"])==median(float(v["baseline_J"]) for v in group)
    assert all(int(r["distinct_certificates"])<=24 for r in effort)
    primary=("Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint")
    assert all(sum(r["scope"]=="formal" and r["arm"]==a for r in pairs)==88 for a in primary)

    reg=csv_rows(HERE/"four_cuts_regression.csv")
    assert len({r["tag"] for r in reg})==109
    assert all(r["baseline_status"]==r["status"] and r["jobs_hash"]==lookup[r["tag"]]["jobs_hash"] for r in reg)
    worse=[r for r in reg if r["increase_pct"] and abs(float(r["increase_pct"]))>1e-7]
    assert len(worse)==1 and worse[0]["tag"]=="loose" and float(worse[0]["increase_pct"])>.25
    assert not read_json(HERE/"four_cuts_decision.json")["adopt"]
    archive=HERE/"evidence"
    index=read_json(archive/"index.json")
    assembled={}
    for name in sorted(set(index.values())):
        d=json.loads(gzip.decompress((archive/name).read_bytes()))
        assert all(index[k]==name for k in d) and assembled.keys().isdisjoint(d)
        assembled.update(d)
    assert assembled.keys()==index.keys()
    for r in (z for z in reg if z["source"].startswith("raw/")):
        d=assembled[r["source"]]
        assert r["winner"]==(d["winner"] or "") and r["jobs_hash"]==d["jobs_hash"]
        assert not d["J"] or abs(float(r["J"])-d["J"])<1e-10

    entries=csv_rows(HERE/"entry_checks.csv")
    assert len(entries)==10
    assert {r["status"] for r in entries}=={"safe","invalid_history","proven_infeasible"}
    t=csv_rows(PROJECT/"confirmation/timing.csv")
    assert len(t)==12
    for f in (HERE/"REPORT_zh.md",PROJECT/"compact/MATH_zh.md"):
        for link in re.findall(r"\]\(([^)]+)\)",f.read_text(encoding="utf8")):
            if link=="manifest.json" or link.startswith("http"):continue
            assert (f.parent/link).is_file(),(f,link)
    print("Verified declarations, both search paths, 127 conditions, 669 baseline records, 109 regressions and 10 entries.")


def seal_data():
    own=[p for p in HERE.iterdir() if p.is_file() and p.name!="manifest.json"]
    own.extend(HERE.glob("figures/*.png"))
    own.extend(HERE.glob("evidence/*.gz"))
    own.append(HERE/"evidence/index.json")
    files=set(own+[PROJECT/f for f in CODE+REFERENCE])
    for r in csv_rows(HERE/"figure_sources.csv"):
        files.update((ROOT/r["figure"],PROJECT/r["source"],PROJECT/r["generator"]))
    return dict(base_commit="249e2eaf5f26b799cd0d652b35883dcfecb8cf9a",
                profile=(PROJECT/"final_algorithm/frozen_profile.json").relative_to(ROOT).as_posix(),
                method="sha256",files={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--seal",action="store_true")
    args=parser.parse_args()
    check()
    path=HERE/"manifest.json"
    seal=seal_data()
    if args.seal:
        path.write_bytes((json.dumps(seal,indent=2)+"\n").encode())
    else:
        assert read_json(path)==seal
    print("Verified",len(seal["files"]),"sealed files.")

"""Verify, index and archive the parameter evidence by experimental arm."""
import csv
import gzip
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
RAW=HERE/"raw"
ARCHIVE=HERE/"evidence"


def load_csv(name):
    with (HERE/name).open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def choose():
    sys.path.insert(0,str(HERE))
    from study_params import spec
    from recommend import recommend,matrix_path
    winner=recommend()
    selected=spec(winner)
    baseline=spec("Default")
    settings=dict(base_commit="e29899bb2af50609b3cf429207ae37f52aac6487",algorithm="MixedPrefix",
        selection=winner,configuration=selected,reference=baseline,
        fixed=dict(recipe_per_clock_pair=3,dvfs_mappings=4,search_seconds=600,
                   max_distinct_certificates=selected["seeds"]+4,
                   phase_policy="published_mixed_phases",temperature_reference_C=35),
        evidence=dict(screen="screen.csv",stress_and_holdout="combinations.csv",matrix=matrix_path(winner),timing="timing_summary.csv"))
    (HERE/"final_config.json").write_bytes((json.dumps(settings,indent=2)+"\n").encode())


def archive():
    ARCHIVE.mkdir(exist_ok=True)
    records={f"raw/{f.name}":json.loads(gzip.decompress(f.read_bytes())) for f in sorted(RAW.glob("*.json.gz"))}
    def encode(d):
        return gzip.compress(json.dumps(d,separators=(",",":"),allow_nan=False).encode(),mtime=0)
    index={}
    groups=[];current={}
    for name,d in records.items():
        if current and len(encode(dict(current,**{name:d})))>65000:
            groups.append(current);current={}
        current[name]=d
    if current:groups.append(current)
    for i,group in enumerate(groups,1):
        name=f"batch_{i:02d}.json.gz"
        (ARCHIVE/name).write_bytes(encode(group))
        assert json.loads(gzip.decompress((ARCHIVE/name).read_bytes()))==group
        index.update((key,name) for key in group)
    (ARCHIVE/"index.json").write_bytes((json.dumps(index,indent=2)+"\n").encode())
    return records


def verify(records):
    screen=load_csv("screen.csv")
    rank=load_csv("ranking.csv")
    assert len(rank)==42 and len({(r["arm"],r["tag"]) for r in screen})==len(screen)
    for csv_name in ("screen.csv","combinations.csv","regression.csv","check768_regression.csv","check384_regression.csv","diagnosis.csv"):
        if not (HERE/csv_name).exists(): continue
        for r in load_csv(csv_name):
            if r["source"].startswith("raw/"):
                v=records[r["source"]]
                assert r["jobs_hash"]==v["jobs_hash"] and r["winner"]==(v["winner"] or "")
            assert bool(r["J"])==(r["status"]=="safe") and bool(r["baseline_J"])==(r["baseline_status"]=="safe")
            if r["increase_pct"]:assert abs(float(r["increase_pct"])-100*(float(r["J"])/float(r["baseline_J"])-1))<1e-8
    if (HERE/"regression.csv").exists():
        for arm in {r["arm"] for r in load_csv("regression.csv")}:
            assert sum(r["arm"]==arm for r in load_csv("regression.csv"))==109
    if (HERE/"timing.csv").exists():
        r=load_csv("timing.csv")
        assert len(r)==12 and all(0<float(x["first_safe_s"])<=float(x["wall_s"]) for x in r if x["first_safe_s"])
    print(len(screen),"one-factor entries;",len(records),"new, replayed or equivalent archived records")


if __name__=="__main__":
    records=archive()
    verify(records)
    choose()

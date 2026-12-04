"""Check and merge the receipt rows returned by the native and extended jobs."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from replay_pool import HERE, read_csv, write_csv, write_json


def merge(source, out):
    raw = source.read_bytes()
    jobs = json.loads(gzip.decompress(raw) if source.suffix==".gz" else raw)
    trials, beams, hosts = [], [], []
    completed = set()
    for job in jobs:
        records = job["trials"]
        model = job["model"]
        assert model not in completed
        assert all(r["model"]==model for r in records)
        assert len({(r["case"],r["method"],r["repeat"]) for r in records})==len(records)
        if job["conclusion"]=="success":
            assert len(records)==job["account"]["count"]==24
            assert job["account"]["new_nominal_s"]==24*60
            assert abs(sum(r["cpu_s"] for r in records)-job["account"]["cpu_s"])<1e-8
        for row in records:
            assert row["safe"] in (0,1)
            cuts = [row[f"safe_at_{t}"] for t in (5,10,20,30,45,55,60)]
            assert cuts==sorted(cuts) and cuts[-1]==row["safe"]
            if row["safe"]:
                assert 0<=row["first_safe_s"]<=60 and row["best_peak_C"]<=80 and row["best_energy_J"]>0
            assert row["hot"]<=row["certified"]
            assert row["unique_search_hot"]<=row["unique_search_certified"]<=row["certified"]
        for case in {r["case"] for r in records}:
            # The methods for each closed instance used one physical core.
            assert len({r["core"] for r in records if r["case"]==case})==1
        trials.extend(dict(**r,run_id=job["run_id"],job_id=job["job_id"]) for r in records)
        beams.extend(job.get("beams",[]))
        hosts.append({k:v for k,v in job.items() if k not in ("trials","beams")})
        completed.add(model)
    prereg = {(r["model"],r["case"],r["method"],int(r["repeat"])) for r in
              read_csv(HERE/"results/formal_matrix.csv") if r["execution"]=="unissued"}
    seen = {(r["model"],r["case"],r["method"],r["repeat"]) for r in trials}
    assert len(seen)==len(trials) and seen<=prereg and len(prereg)==312
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"formal_cells.csv",sorted(trials,key=lambda r:(r["model"],r["case"],r["order"])))
    if beams:
        write_csv(out/"beam_pairs_by_trial.csv",beams)
        grouped = defaultdict(list)
        for e in beams:
            grouped[e["model"]].append(e)
        write_csv(out/"beam_pairs_by_model.csv",[
            dict(model=m,trial_pairs=len(rows),paired_windows=sum(r["windows"] for r in rows),
                 different_path_order=sum(r["changed"] for r in rows),
                 disjoint_kept_paths=sum(r["no_shared_paths"] for r in rows))
            for m,rows in sorted(grouped.items())])
    write_json(out/"workflows.json",dict(jobs=hosts,new_receipts=len(trials),
        unobserved=len(prereg)-len(trials),outcomes=dict(Counter(r["outcome"] for r in trials))))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    merge(args.source,args.output)

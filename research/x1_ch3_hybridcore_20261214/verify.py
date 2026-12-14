"""Read-only verification of report inputs. Standard library, no solver invocation."""
import collections
import csv
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from hybrid import ARMS, TAGS, digest, encoded
from summarize import collect, read_csv, sha, STAGES


def check(target):
    recs, _ = collect(target)
    tb, diag = target / "tables", target / "audit"
    assert len(recs)==40
    assert len({r["run"] for r in recs})==40
    calls={r["run"]:r for r in read_csv(tb/"calls.csv")}
    groups=collections.defaultdict(list)
    for r in recs:
        groups[r["tag"],r["arm"]].append(r)
        s=calls[r["run"]]
        assert s["raw_sha256"]==digest((target/"raw"/(r["run"]+".json")).read_bytes())
        assert s["winner"]==(r["winner"] or "") and s["status"]==r["status"]
        assert s["pick_hash"]==sha(r["picks"]) and s["seed_hash"]==sha(r["seeds"])
        assert float(s["sec"])==r["sec"]
        for k in STAGES:
            assert float(s[k+"_s"])==r["stage_s"][k]
        if r["winner"]:
            for k in ("J","upper_C","event_peak_C","sample_peak_C"):
                assert float(s[k])==r[k]
        assert digest((target/"inputs"/(r["source"]+".json")).read_bytes())==r["source"]
    assert len(calls)==40 and len(groups)==24
    assert set(groups)=={(tag,arm) for tag in TAGS for arm in ARMS}
    assert {f.stem for f in (target/"inputs").glob("*.json")}=={r["source"] for r in recs}
    for key,file,column in (("picks","nominations","seed"),("seeds","seeds","seed"),
                            ("joint_results","nominations","joint")):
        saved=collections.defaultdict(list)
        for r in read_csv(tb/(file+".csv")):
            saved[r["run"]].append(r[column])
        for r in recs:
            assert saved[r["run"]]==r[key]
    timing=read_csv(tb/"timing.csv")
    quality=read_csv(tb/"quality.csv")
    assert len(quality)==len(timing)==24
    for v in timing:
        a=groups[v["tag"],v["arm"]]
        vals=[r["sec"] for r in a]
        assert len(vals)==int(v["n"])==(3 if v["tag"] in ("heavy_8","four_mix_8") else 1)
        assert [float(v[k]) for k in ("min_s","median_s","max_s")]==[min(vals),median(vals),max(vals)]
        assert int(v["within_20"])==sum(x<=20 for x in vals)
    for v in quality:
        records=groups[v["tag"],v["arm"]]
        assert int(v["safe_runs"])==sum(r["status"]=="safe" for r in records)
        assert v["winner"]==(records[0]["winner"] or "")
        if records[0]["J"]:
            assert float(v["J"])==records[0]["J"]
    stats={(r["tag"],r["arm"]):r for r in read_csv(diag/"search.csv")}
    assert set(stats)==set(groups)
    detail=json.loads((diag/"details.json").read_bytes())
    for (tag,arm),v in stats.items():
        r=groups[tag,arm][0]
        assert v["replay_sha256"]==sha(r["trace"]["replay"])
        assert int(v["unique_replays"])==len(r["trace"]["replay"])
        proof=detail[tag+"/"+arm]
        if v["route"]=="thermal":
            z=proof["check"]
            assert z["min_entry"]>=0 and z["leaves_scored"]+z["excluded"]==z["total"]
            assert z["total"]==r["stats"]["recipe_product"]
            if tag=="heavy_3":
                assert z["excluded"]==0
            assert sum(proof["actual_by_stage"])==int(v["generated"])
        if v["route"]=="additive":
            assert [q["source"] for q in proof["streams"]]==["free","linked"]
            assert sum(sum(q["actual_steps"]) for q in proof["streams"])==int(v["generated"])
    thermal=read_csv(diag/"thermal_order.csv")
    mapping=read_csv(diag/"mapping_order.csv")
    pair=read_csv(diag/"pair_order.csv")
    merges=read_csv(diag/"mapping_merge.csv")
    for tag in TAGS:
        for arm in ARMS:
            v=stats[tag,arm]
            if v["route"]=="thermal":
                seq=[x for x in thermal if x["tag"]==tag and x["arm"]==arm]
                assert len(seq)==384
                assert sum((x["path"],x["proxy_J"])==(x["reference_path"],x["reference_J"])
                           for x in seq)==int(v["matches"])
            elif v["route"]=="additive":
                merged=[x for x in merges if x["tag"]==tag and x["arm"]==arm]
                assert len(merged)==int(v["terminal_records"])
                assert sum(x["duplicate"]=="0" for x in merged)==int(v["unique_replays"])
                for stream in ("free","linked"):
                    seq=[x for x in mapping if x["arm"]==arm and x["source"]==stream]
                    assert len(seq)==384 and [int(x["position"]) for x in seq]==list(range(1,385))
            else:
                seq=[x for x in pair if x["tag"]==tag and x["arm"]==arm]
                assert len(seq)==int(v["terminal_records"])
    print("Verified 40 serial calls, 24 case-method pairs, 6 inputs and archived order diagnostics.")
    print("Safe calls:",sum(r["status"]=="safe" for r in recs))
    print("Differences vs. the first Base run:",
          {k:sum(v[k]=="0" for v in calls.values()) for k in calls[recs[0]["run"]] if k.startswith("same_")})
    print("Proxy ordering mismatches:",sum(int(v["complete_examined"])-int(v["matches"])
                                          for v in stats.values() if v["matches"]))


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else HERE/"results")

"""Materialize registered comparisons using the frozen input, schedule and receipt identifiers."""
import csv
import gzip
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "compact")]
from study import condition, table
from controls import config, signature, ROWS
from experiments import CASES, METHODS, REPEATED

INDEX = json.loads((PROJECT / "compact/evidence/index.json").read_bytes())


@lru_cache(maxsize=4)
def bundle(name):
    return json.loads(gzip.decompress((PROJECT / "compact/evidence" / name).read_bytes()))


def receipt(key):
    return bundle(INDEX[key])[key]


def write(name, rows):
    with (HERE / name).open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def catalog():
    families = {r["case"]: r["panel"] for r in table("synthesis/regression.csv")}
    controls = {r["run"]: config(r) for r in ROWS}
    rows = []
    for r in table("compact/regression.csv") + table("compact/holdout.csv"):
        tag = r["tag"]
        d = receipt(r["source"])
        c = controls[tag] if tag in controls else condition(tag)
        assert signature(c) == signature(d["case"]) and r["jobs_hash"] == d["jobs_hash"]
        assert (r["winner"] or None) == d["winner"] and r["status"] == d["status"]
        if d["winner"]:
            assert abs(float(r["J"]) - d["J"]) < 1e-7 and float(r["upper_C"]) <= c["limit_C"] + 1e-7
        n = c["counts"]
        base = dict(panel=r["panel"], family=families.get(tag, r["panel"]), tag=tag, case=c["id"],
                    classes=len(n[0]), scenes=len(n), distinct_rates=len(set(map(tuple, n))), counts=json.dumps(n),
                    requests=sum(map(sum,n))*c["scene_s"], scene_s=c["scene_s"], deadline_ms=c["deadline_ms"],
                    tail_ms=c["tail_ms"], plant=c["plant"], profile=c.get("profile"), history_period=c["history_period"],
                    entry_clock=c["entry_clock"], ambient_C=c.get("ambient_C",35), limit_C=c["limit_C"])
        rows.append(dict(base, **{k:r[k] for k in ("jobs_hash","status","J","peak_C","upper_C","winner","full_J","full_status","increase_pct")},
                         source=r["source"], bundle=INDEX[r["source"]]))
    assert len({r["tag"] for r in rows}) == len(rows) == 127
    write("conditions.csv", rows)
    return {r["tag"]:r for r in rows}


def pair(r, method, status, energy, peak, winner, source, digest, scope=None):
    assert digest == r["jobs_hash"] and bool(energy) == (status == "safe"), (method,r["tag"],status)
    e = float(energy) if energy else None
    return dict(scope=scope or r["panel"], family=r["family"], tag=r["tag"], classes=r["classes"], arm=method,
                baseline_status=status, baseline_J=e, baseline_peak_C=peak, baseline_winner=winner,
                status=r["status"], J=r["J"], peak_C=r["peak_C"], upper_C=r["upper_C"], winner=r["winner"],
                saving_pct=100*(1-float(r["J"])/e) if r["J"] and e else None, jobs_hash=digest, source=source)


def baseline(catalog):
    pairs = []
    runs = table("comprehensive/runs.csv")
    for b in table("synthesis/baseline_pairs.csv"):
        if b["arm"] == "Random median":
            continue
        r = catalog[b["case"]]
        assert r["panel"] == "formal" and r["family"] == b["panel"] and b["final_status"] == r["full_status"]
        if b["final_J"]: assert abs(float(b["final_J"])-float(r["full_J"])) < 1e-7
        pairs.append(pair(r, b["arm"], b["baseline_status"], b["baseline_J"], b["baseline_peak_C"],
                          b["baseline_winner"], b["source"], b["jobs_hash"]))
    for r in catalog.values():
        if r["panel"] != "formal": continue
        if r["status"] == "invalid_history":
            d = receipt(r["source"])
            assert not d["history"]["safe"] and not d["certs"]
            for arm in METHODS:
                pairs.append(pair(r, arm, "invalid_history", None, None, None, "common_history:"+r["source"],r["jobs_hash"]))
        if r["family"] == "adjacent_deadline":
            file = "evidence/"+r["tag"]+"_baselines.json.gz"
            data = json.loads(gzip.decompress((HERE/file).read_bytes()))
            assert signature(condition(r["tag"])) == signature(data["case"])
            for arm,b in data["methods"].items():
                cert = b["certificate"] or {}
                pairs.append(pair(r,arm,"safe" if b["winner"] else "no_safe_schedule_found", cert.get("J"),
                                  cert.get("peak"),b["winner"],file,data["jobs_hash"]))
    # The controlled panel can repeat official inputs. Its denominator stays separate.
    for r in (v for v in catalog.values() if v["panel"] == "controlled"):
        for b in runs:
            if b["arm"] not in METHODS+("Reference-objective",) or b["rep"] != "1": continue
            if (b["case"],b["jobs_hash"]) != (r["case"],r["jobs_hash"]): continue
            if (float(b["ambient_C"]),float(b["limit_C"]),b["history_period"] or None) != (
                r["ambient_C"], r["limit_C"],str(r["history_period"]) if r["history_period"] is not None else None): continue
            assert json.loads(b["counts"]) == json.loads(r["counts"]) and int(b["tail_ms"]) == r["tail_ms"] and b["plant"] == r["plant"]
            pairs.append(pair(r,b["arm"],b["status"],b["J"],b["peak_C"],b["winner"],"comprehensive/runs.csv#"+b["run"],b["jobs_hash"]))
    random_runs = [b for b in runs if b["arm"] == "Random"]
    random_groups = defaultdict(list)
    detail = []
    for b in random_runs:
        r = catalog[b["case"]]
        assert r["ambient_C"] == float(b["ambient_C"]) and r["limit_C"] == float(b["limit_C"])
        assert (r["history_period"] or None) == (int(b["history_period"]) if b["history_period"] else None)
        assert json.loads(r["counts"]) == json.loads(b["counts"]) and r["plant"] == b["plant"]
        d = pair(r,"Random",b["status"],b["J"],b["peak_C"],b["winner"],"comprehensive/runs.csv#"+b["run"],b["jobs_hash"])
        detail.append(dict(d,seed=b["seed"],rep=b["rep"],baseline_certs=b["certificates"],baseline_upper_C=b["upper_C"]))
        random_groups[r["tag"]].append(d)
    write("random_seeds.csv", detail)
    for tag, group in random_groups.items():
        assert {int(d["seed"]) for d in detail if d["tag"] == tag} == {17,29,43} and len(group)==3
        safe = [d for d in group if d["baseline_status"]=="safe"]
        pairs.append(pair(catalog[tag],"Random median","safe" if safe else "no_safe_schedule_found",
                          median(d["baseline_J"] for d in safe) if safe else None,
                          median(float(d["baseline_peak_C"]) for d in safe) if safe else None,None,
                          "random_seeds.csv#"+tag,catalog[tag]["jobs_hash"]))
    assert len({(r["scope"],r["tag"],r["arm"]) for r in pairs}) == len(pairs)
    for arm in METHODS[:6]:
        assert sum(r["scope"]=="formal" and r["arm"]==arm for r in pairs)==88
    write("baseline_pairs.csv",pairs)
    groups=defaultdict(list)
    for r in pairs:
        for group in {r["family"],"all"}:
            groups[r["scope"],group,r["arm"]].append(r)
    summaries=[]
    for (scope,family,arm),rows in sorted(groups.items()):
        both=[r for r in rows if r["saving_pct"] is not None]
        summaries.append(dict(scope=scope,family=family,arm=arm,n=len(rows),safe=sum(r["status"]=="safe" for r in rows),
            baseline_safe=sum(r["baseline_status"]=="safe" for r in rows),paired=len(both),
            **{out:mean(float(r[k]) for r in both) if both else None for out,k in
               (("mean_saving_pct","saving_pct"),("mean_J","J"),("baseline_mean_J","baseline_J"),
                ("mean_peak_C","peak_C"),("baseline_mean_peak_C","baseline_peak_C"))},
            min_saving_pct=min((r["saving_pct"] for r in both),default=None)))
    write("baseline_summary.csv",summaries)


def controls(catalog):
    rows=[]
    for tag in CASES + ("alternate_8@52.9","PHHI@49.55"):
        r = catalog[tag]
        src = r["source"]
        d = receipt(src)
        seeds = [e["id"] for e in d["events"] if e["stage"]=="construct"]
        def append(arm,k,cs,source,calls,kind,hash_value):
            assert hash_value==r["jobs_hash"]
            cert=cs[k] if k else {}
            rows.append(dict(tag=tag,arm=arm,kind=kind,status="safe" if k else "no_safe_schedule_found",
                J=cert.get("J"),peak_C=cert.get("peak"),upper_C=cert.get("upper"),winner=k,default_J=r["J"],
                increase_pct=100*(cert["J"]/float(r["J"])-1) if k and r["J"] else None,
                nominations=calls,jobs_hash=hash_value,source=source))
        for arm,cap in (("MixedPrefix",4),("NoDVFS",0),("Map1",1),("Map2",2),("NoRecovery",0 if d["recovery"] else 4)):
            keys = set(seeds + d["joint"][:cap])
            k = min((k for k in keys if d["certs"][k]["safe"]),key=lambda k:(d["certs"][k]["J"],k),default=None)
            if arm=="MixedPrefix": assert k==d["winner"]
            append(arm,k,d["certs"],src,min(cap,len(d["picks"])),"archived_prefix",d["jobs_hash"])
        for f in sorted((HERE/"evidence").glob(tag+"_*.json.gz")):
            v=json.loads(gzip.decompress(f.read_bytes()))
            assert signature(d["case"])==signature(v["case"])
            assert v["single_factor"] == f.name[len(tag)+1:-8]
            append(v["single_factor"],v["winner"],v["certs"],"evidence/"+f.name,v["nominations"],"rerun",v["jobs_hash"])
        if tag in REPEATED:
            # Identical direct first-window policy on these inputs, one local capacity instead of five.
            key=f"receipts/{tag}_OneWindow_0.json.gz"
            v=receipt(key)
            assert signature(d["case"])==signature(v["case"])
            append("OneCapacity",v["winner"],v["certs"],key,v["nominations"],"archived_direct",v["jobs_hash"])
    write("factor_controls.csv",rows)


if __name__=="__main__":
    data=catalog()
    baseline(data)
    controls(data)

"""Cross-check safety, effort limits and provenance in the published study."""
import csv
import gzip
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent


def table(name):
    with (HERE/name).open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def check():
    bundles=HERE/"evidence"
    index=json.loads((bundles/"index.json").read_bytes())
    raw={}
    for f in sorted(set(index.values())):
        group=json.loads(gzip.decompress((bundles/f).read_bytes()))
        assert group.keys().isdisjoint(raw) and all(index[k]==f for k in group)
        raw.update(group)
    assert raw.keys()==index.keys()
    rows=table("factors.csv")
    assert len({(r["factor"],r["tag"]) for r in rows})==len(rows)
    for r in rows:
        k=r["source"]
        assert (r["status"]=="safe")==bool(r["J"])
        if r["increase_pct"]:
            assert abs(float(r["increase_pct"])-100*(float(r["J"])/float(r["baseline_J"])-1))<1e-9
        if not k.startswith("raw/"):
            continue
        d=raw[k]
        assert (d["winner"] or "")==r["winner"] and d["jobs_hash"]==r["jobs_hash"]
        assert d["nominations"]<=4
        cap=int(d["arm"][4:]) if d["arm"].startswith("Seed") else 20
        checks=int(d["arm"][5:]) if d["arm"].startswith("Check") else 1536
        assert d["certificates"]<=cap+4 and d["seeds"]<=cap and d["checks"]<=checks
        if d["status"]=="safe":
            assert d["schedule"] and d["upper_C"]<=d["case"]["limit_C"]+1e-7
    if (HERE/"formal_drop9800.csv").exists():
        rows=table("formal_drop9800.csv")
        assert len({r["tag"] for r in rows})==88
        for r in rows:
            assert bool(r["J"])==(r["status"]=="safe") and len(r["jobs_hash"])==64
            if r["J"]:assert float(r["upper_C"])<=80+1e-7
    mixed=table("mixed_regression.csv")
    assert len(mixed)==109 and sum(r["source"].startswith("raw/") for r in mixed)==4
    assert len({(r["panel"],r["tag"]) for r in mixed})==109
    assert all(r["status"]==r["baseline_status"] for r in mixed)
    timing=HERE/"timing.csv"
    if timing.is_file():
        runs=table("timing.csv")
        assert len(runs)==9
        for arm in {r["arm"] for r in runs}:
            group=[r for r in runs if r["arm"]==arm]
            assert len(group)==3 and len({r["winner"] for r in group})==1
            assert all(0<float(r["first_safe_s"])<=float(r["wall_s"]) for r in group)
    assert len(table("proxy_summary.csv"))==6
    assert len(table("micro_exact.csv"))==2
    print("Verified",len(raw),"experimental receipts and numerical summaries")


if __name__=="__main__":
    check()

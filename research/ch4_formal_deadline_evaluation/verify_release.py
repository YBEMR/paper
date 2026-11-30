"""Verify all compressed archives, step evidence and one recovered trace per load level."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from analyze import HERE, OUT, CASES, LEVELS, data, key
from restore import read_archive, restore
from registered import REGISTRATION


def main():
    ledger = data.read_json(OUT/"storage_ledger.json")
    for wave in ledger["waves"]:
        assert set(wave["restored"])<=set(map(str,LEVELS))
        assert wave["cleaned_raw_bytes"] == wave["raw_allocated_bytes"]
        assert wave["minimum_host_free_bytes"] >= 3*2**30
        for path,digest in wave["archive_sha256"].items():
            assert sha256((OUT/path).read_bytes()).hexdigest()==digest
    registered = data.read("cells")+data.read("unstarted")
    assert len(registered)==len({key(r) for r in registered})==324
    assert Counter(int(r["deadline_ms"]) for r in registered)=={pct:108 for pct in LEVELS}
    cell_rows = {key(r):r for r in data.read("cells")}
    snapshots = defaultdict(set)
    for record in data.read("snapshots"):
        snapshots[key(record)].add(int(record["seconds"]))
    for identity, row in cell_rows.items():
        assert int(row["requests"])==REGISTRATION[row["case"],int(row["deadline_ms"])]["requests"]
        assert snapshots[identity]==({5,10,15,20,30,60} if row["arm"]=="Ch3-60" else {5,10,15,20})
        if row["safe"]=="1":
            assert 0<float(row["first_s"])<=float(row["last_s"])<=float(row["bound"])
            assert float(row["peak_C"])<=80 and float(row["slack_ms"])>=0
        r=OUT/f"D{row['deadline_ms']}"/"audit"/row["case"]/f"r{row['rep']}-{row['arm']}.json"
        detail=data.read_json(r)
        assert detail["receipt"]["deadline_ms"]==int(row["deadline_ms"])
        maps=sum(e["event"]=="map_start" for e in detail["refine"])
        if detail["pause"]:
            assert row["arm"]=="Ch4"
            assert maps+1<=4 and detail["pause"][0]["search_delivery_s"]<=14
            assert detail["pause"][0]["until"]-detail["pause"][0]["start_s"]<=3.00000001
    steps = defaultdict(list)
    for row in data.read("steps"):
        steps[int(row["deadline_ms"]),row["case"]].append(row)
    calls = Counter()
    indexed = defaultdict(list)
    for row in data.read("certificates"):
        calls[row["stage"]]+=1
        indexed[int(row["deadline_ms"]),row["case"]].append(row)
    audit = dict(registered=324,executed=ledger["started"],not_started=ledger["unstarted"],
                 archives=0,verified_retained_steps=0,recovered=[],certificate_counts=dict(calls))
    for t in LEVELS:
        recovered = False
        for case in CASES:
            c = case["id"]
            p = OUT/f"D{t}/evidence"/f"{c}.tar.gz"
            rows = steps[t,c]
            if not p.is_file():
                assert not rows
                continue
            files = read_archive(p)
            audit["archives"]+=1
            for row in rows:
                plan=files[f"plans/{row['plan']}.json"]
                cert=files[f"certificates/{row['certificate_sha256']}.json"]
                assert sha256(plan.strip()).hexdigest()==row["plan"]
                assert sha256(cert).hexdigest()==row["certificate_sha256"]
                assert json.loads(plan)["case"]==REGISTRATION[c,t]["case"]
                assert (f"traces/{row['plan']}.npz" in files)==(c in {"N02","N08","N12"})
                audit["verified_retained_steps"]+=1
            if not recovered:
                candidates = rows[::-1]+indexed[t,c]
                kept=next((r for r in candidates if f"plans/{r['plan']}.json" in files and
                           f"certificates/{r['certificate_sha256']}.json" in files),None)
                if kept:
                    restore(files,kept,REGISTRATION[c,t])
                    recovered=True
                    audit["recovered"].append(dict(deadline_ms=t,flow=c,plan=kept["plan"],status=kept["status"]))
    size = sum(p.stat().st_size for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert size <=300*10**6
    audit.update(passed=True, bytes_at_verification=size)
    data.dump(OUT/"archive_verification.json",audit)
    print(audit)


if __name__=="__main__":
    main()

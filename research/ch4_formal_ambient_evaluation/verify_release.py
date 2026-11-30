"""Verify all compressed archives, step evidence and one recovered trace per temperature."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from analyze import HERE, OUT, CASES, TEMPS, data, key
from restore import read_archive, restore


def main():
    ledger = data.read_json(OUT/"storage_ledger.json")
    for wave in ledger["waves"]:
        assert wave["cleaned_raw_bytes"] == wave["raw_allocated_bytes"]
        assert wave["minimum_host_free_bytes"] >= 3*2**30
        for path,digest in wave["archive_sha256"].items():
            assert sha256((OUT/path).read_bytes()).hexdigest()==digest
    steps = defaultdict(list)
    for row in data.read("steps"):
        steps[int(row["temperature"]),row["case"]].append(row)
    calls = Counter()
    for row in data.read("certificates"):
        calls[row["stage"]]+=1
    audit = dict(registered=324,executed=ledger["started"],not_started=ledger["unstarted"],
                 archives=0,verified_retained_steps=0,recovered=[],certificate_counts=dict(calls))
    for t in TEMPS:
        recovered = False
        for case in CASES:
            c = case["id"]
            p = OUT/f"T{t}/evidence"/f"{c}.tar.gz"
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
                assert json.loads(plan)["case"].endswith(f"_T{t}")
                assert (f"traces/{row['plan']}.npz" in files)==(c in {"N02","N08","N12"})
                audit["verified_retained_steps"]+=1
            if rows and not recovered:
                restore(files,rows[-1],case["word"],t)
                recovered=True
                audit["recovered"].append(dict(temperature=t, flow=c, plan=rows[-1]["plan"]))
    size = sum(p.stat().st_size for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert size <=300*10**6
    audit.update(passed=True, bytes_at_verification=size)
    data.dump(OUT/"archive_verification.json",audit)
    print(audit)


if __name__=="__main__":
    main()

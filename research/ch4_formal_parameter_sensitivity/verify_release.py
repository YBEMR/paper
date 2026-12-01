"""Independently verify parameter-study registrations, preserved early evidence and light archives."""
from collections import Counter,defaultdict
from hashlib import sha256
import json

from analyze import ARMS, CASES, HERE, OUT, data, key
from parameters import CLOCKS
from restore import read_archive, restore


def main():
    ledger=data.read_json(OUT/"storage_ledger.json")
    observations=data.read("cells")
    cells={key(x):x for x in observations}
    blocked={key(x):x for x in data.read("unstarted")}
    assert len(cells)==len(observations) and cells.keys().isdisjoint(blocked)
    assert Counter(k[1] for k in list(cells)+list(blocked))=={a:36 for a in ARMS}
    stages=defaultdict(set)
    for r in data.read("snapshots"):
        stages[key(r)].add(int(r["seconds"]))
    for k,r in cells.items():
        assert stages[k]=={s for s in (5,10,15,20,30,60) if s<=CLOCKS[r["arm"]].total}
        if r["safe"]=="1":
            assert 0<float(r["first_s"])<=float(r["last_s"])<=float(r["bound"])
            assert float(r["peak_C"])<=80 and float(r["slack_ms"])>=0
        if CLOCKS[r["arm"]].chapter==3:
            assert r["early_started"]=="0" and r["early_resumed"]=="0"
        if r["early_started"]=="1":
            assert 0<float(r["early_available_s"])<=CLOCKS[r["arm"]].early+1e-8
            assert int(r["post_resume_checks"] or 0)>=0
            assert 1+int(r["tail_nominated"])<=4 and 1+int(r["tail_started"])<=4
    for wave in ledger["waves"]:
        assert wave["minimum_volume_free_bytes"]>=3*2**30
        assert wave["raw_allocated_bytes"]==wave["cleaned_raw_bytes"]
        for path,digest in wave["archive_sha256"].items():
            assert sha256((OUT/path).read_bytes()).hexdigest()==digest
    selected=defaultdict(list)
    for r in data.read("steps"):
        selected[r["case"]].append(r)
    early=defaultdict(list)
    for r in data.read("certificates"):
        if r["stream"]=="early":
            early[r["case"]].append(r)
    witnesses=[]
    verified_steps=verified_early=count=0
    for obj in CASES:
        c=obj["id"]
        p=OUT/"evidence"/f"{c}.tar.gz"
        if not p.exists():
            assert not selected[c] and not early[c]
            continue
        count+=1
        contents=read_archive(p)
        for row in selected[c]+early[c]:
            plan=contents[f'plans/{row["plan"]}.json']
            cert=contents[f'certificates/{row["certificate_sha256"]}.json']
            assert sha256(plan.strip()).hexdigest()==row["plan"]
            assert sha256(cert).hexdigest()==row["certificate_sha256"]
            expected=sha256(json.dumps([v[0] for v in json.loads(plan)["rows"][1::3]],separators=(",",":")).encode()).hexdigest()
            assert expected==row["mapping_sha256"]
        verified_steps+=len(selected[c])
        verified_early+=len(early[c])
        for row in selected[c]:
            if row["arm"] not in {d["arm"] for d in witnesses}:
                restore(contents,row,obj["word"],35)
                witnesses.append(dict(case=c,arm=row["arm"],plan=row["plan"]))
    s=sum(p.stat().st_size for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert s<300*10**6
    data.dump(OUT/"archive_verification.json",dict(passed=True,registered=324,started=len(cells),
        blocked=len(blocked),archives=count,verified_steps=verified_steps,verified_early=verified_early,
        restored=witnesses,bytes_at_verification=s))
    print("Verified",count,"archives,",verified_steps,"steps and",verified_early,"early certificates")


if __name__=="__main__":
    main()

"""Locate schedules by full SHA-256. An equal digest only recovers the plan bytes.
Every recovered plan must be checked on its own calendar and thermal input.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

def inventory():
    plans={}
    def add(key,seq,loc):
        if key and seq is not None and len(seq)>0:
            plans.setdefault(key,(seq,loc))
    for folder in ("formal_energy/results","four_task_tight/results","deadline_quota/results",
                   "multiscene/results","release/evidence","compact/evidence","design_basis/evidence",
                   "synthesis/evidence","prefinal_quality/results","comprehensive"):
        files=(REF/folder).rglob("*.json.gz") if folder!="comprehensive" else [REF/"comprehensive/evidence.json.gz"]
        for f in sorted(files):
            r=data(f)
            loc=f.relative_to(REF).as_posix()
            if "case" in r or "jobs_hash" in r:
                records=[("",r)]
            else:
                records=[("#"+k,v) for k,v in r.items() if isinstance(v,dict)]
            for suffix,d in records:
                name=loc+suffix
                for field in ("plans","winner_modes_times"):
                    for key,seq in (d.get(field) or {}).items():
                        add(key,seq,name)
                for m in (d.get("methods") or {}).values():
                    add(m.get("winner"),m.get("plan"),name)
                add(d.get("winner"),d.get("packed_u16le") or d.get("plan"),name)
    for f in sorted((OUT/"raw").glob("Core_*_1.json")):
        d=data(f)["delivery"]
        add(d["winner"],d["plan"],"new/"+f.name)
    if (OUT/"api/H1_25.json").exists():
        a=data(OUT/"api/H1_25.json")
        add(a["winner"],a["plan"],"new/api/H1_25.json")
    return plans


def targets():
    archive=rows(REF/"freeze/conditions.csv")
    for r in archive:
        if r["winner"]:
            yield r["tag"],"Core","",r["winner"],float(r["J"])
    for name in ("baseline_pairs","random_seeds"):
        for r in rows(REF/f"freeze/{name}.csv"):
            if r["baseline_winner"]:
                yield r["tag"],r["arm"],r.get("rep",""),r["baseline_winner"],float(r["baseline_J"])


if __name__=="__main__":
    plans=inventory()
    print("plan inventory",len(plans))
    tt=list(targets())
    missing=[r for r in tt if r[3] not in plans]
    print(len(tt),"missing",len(missing),collections.Counter(r[1] for r in missing))
    print([r[:3] for r in missing][:14])

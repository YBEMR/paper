"""Check the registered mix rule against frozen slots and native simultaneous-release ordering."""
import csv
import hashlib
import io
import itertools
import json
import subprocess
from collections import Counter
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ORIGINAL = "b7998513e9712775dfe8e26723ff00dd37eac2d9"
HISTORY = "85969e8ed78cbab4d693122819ebe866e0721bb7"
RUNNER_BASE = "1065749859ac447fb5bef76e2dd9627263367777"
REG = "research/ch4_independent_final/registration/"
P1 = "research/m1_transient_thermal_quota_20261126/"
SOURCES = [
    (P1+"frozen/p1/profiles.py", 'rows.sort(key=lambda r:(r["release_ms"],r["stream"]))'),
    (P1+"frozen/preflight.py", "s=max(t,r['release_tick']);t=s+p.dur(3*i,0,0)"),
    (P1+"ledger.py", "for i in range(n):"),
    (P1+"ledger.py", "np.argsort(ends,kind='mergesort')"),
    ("research/m1i_generalization/design.py", 'str(r["stream"])'),
    ("research/m1i_generalization/adapter.py", "self.eng=eng=e.p1.Engine(label,out)"),
    ("research/ch3_center_only/simplified.py", "types, a, b = window_types("),
]
PERCENT = (30, 50, 70)
EXPECTED = (600,640,680,720,800,880,880,960,1040,1160,1280,1400)

def git(*args):
    return subprocess.check_output(["git","-C",str(REPO),*args])

def sha(body):
    return hashlib.sha256(body).hexdigest()

def save_csv(name, rows):
    path = HERE/name
    path.parent.mkdir(exist_ok=True,parents=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer,fieldnames=rows[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_bytes(buffer.getvalue().encode())
    return sha(path.read_bytes())

def save_json(name, obj):
    path = HERE/name
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_bytes((json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode())

def main():
    registry = json.loads(git("show", ORIGINAL+":"+REG+"cases.json"))["cases"]
    rowsums, windows, conflict, source_refs = [], [], [], []
    for path,needle in SOURCES:
        source = git("show", RUNNER_BASE+":"+path)
        blob = git("rev-parse",RUNNER_BASE+":"+path).decode().strip()
        if path.startswith(P1) or "/m1i_generalization/" in path:
            assert git("rev-parse",HISTORY+":"+path).decode().strip()==blob
        hits = [i for i,line in enumerate(source.decode().splitlines(),1) if needle in line]
        assert hits,(path,needle)
        source_refs.append(dict(path=path,blob=blob,line=hits[0],statement=needle,sha256=sha(source)))
    for b,count in zip(registry,EXPECTED,strict=True):
        raw = git("show",ORIGINAL+":"+REG+"inputs/"+b["input"])
        assert sha(raw)==b["input_sha256"]
        original = list(csv.DictReader(io.StringIO(raw.decode())))
        assert len(original)==b["requests"]==count
        assert [int(r["request"]) for r in original]==list(range(count))
        assert original==sorted(original,key=lambda r:(Fraction(r["release_ms"]),r["stream"]))
        for pct in PERCENT:
            proposed, mapping = [], []
            inversions = tied_groups = 0
            for j,scene in enumerate(b["word"]):
                slots = [r for r in original if int(r["scene"])==j]
                assert slots==sorted(slots,key=lambda r:(Fraction(r["release_ms"]),int(r["request"])))
                assert len(slots)==(60 if scene=="L" else 100)
                staged = []
                for k,r in enumerate(slots):
                    kind = "A" if (k+1)*pct//100>k*pct//100 else "B"
                    assert r["stream"][0]==r["kind"]
                    assert Fraction(r["deadline_ms"])-Fraction(r["release_ms"])==300
                    row=dict(r,kind=kind)
                    proposed.append(row)
                    staged.append(row)
                    mapping.append(dict(request=r["request"],scene=j,slot=k,original_stream=r["stream"],
                                        original_kind=r["kind"],proposed_kind=kind,release_ms=r["release_ms"],
                                        deadline_ms=r["deadline_ms"],release_tick=r["release_tick"],deadline_tick=r["deadline_tick"]))
                freq=Counter(x["kind"] for x in staged)
                assert freq["A"]==len(slots)*pct//100
                windows.append(dict(case=b["id"],pct=pct,scene=j,level=scene,A=freq["A"],B=freq["B"]))
                for t,group in itertools.groupby(staged,key=lambda r:r["release_ms"]):
                    tied=list(group)
                    if len(tied)==1:
                        continue
                    tied_groups+=1
                    for left,right in itertools.combinations(tied,2):
                        if left["kind"]=="B" and right["kind"]=="A":
                            inversions+=1
                            conflict.append(dict(case=b["id"],pct=pct,scene=j,release_ms=t,
                                earlier_id=left["request"],earlier_original_stream=left["stream"],
                                earlier_new_kind="B",later_id=right["request"],
                                later_original_stream=right["stream"],later_new_kind="A"))
            assert all(all(x[key]==y[key] for key in x if key!="kind") for x,y in zip(original,proposed,strict=True))
            assert sum(r["kind"]=="A" for r in proposed)==count*pct//100
            prefix=f'inputs/inputs/{b["id"]}_A{pct}'
            request_sha=save_csv(prefix+".csv",proposed)
            map_sha=save_csv(f'inputs/slots/{b["id"]}_A{pct}.csv',mapping)
            rowsums.append(dict(case=b["id"],pct=pct,requests=count,A=count*pct//100,B=count*(100-pct)//100,
                horizon_ticks=b["horizon_ticks"],tied_groups=tied_groups,conflicting_pairs=inversions,
                original_sha256=sha(raw),candidate_sha256=request_sha,slots_sha256=map_sha))
    assert len(rowsums)==36 and all(r["conflicting_pairs"]>0 for r in rowsums)
    save_csv("inputs/registrations.csv",rowsums)
    save_csv("inputs/scenes.csv",windows)
    save_csv("results/order_conflicts.csv",conflict)
    save_json("config/order_audit.json",dict(source=ORIGINAL,code=RUNNER_BASE,source_refs=source_refs,
              base_flows=12,ratio_inputs=36,total_slots=sum(r["requests"] for r in rowsums),
              totals={p:dict(tie_groups=sum(r["tied_groups"] for r in rowsums if r["pct"]==p),
                             reversed_pairs=sum(r["conflicting_pairs"] for r in rowsums if r["pct"]==p)) for p in PERCENT},
              semantics="Type-consistent A*/B* renaming and native sorting cannot preserve original request IDs for every tie. Authorized interface retains original stream as the fixed slot key and uses kind for all profiles and quotas."))
    print("Checked 36 proposed mixes and",len(conflict),"conflicting pairs.")

if __name__=="__main__":
    main()

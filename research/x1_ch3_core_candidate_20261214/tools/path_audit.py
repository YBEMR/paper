"""Reconstruct only the saved search coordinates. No solver, retiming or timing run."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from migrate import *
sys.path.insert(0,str(HY))
from audit import audit

def main():
    metrics=[]; details={}; records=[]
    for t in REPS[:5]:
        z=data(target("Core",t,1))
        f=OUT/"probe"/(t+"_input.json") if t in REPS[1:3] else HY/"results/inputs"/(z["source"]+".json")
        assert sha(f)==z["source"]
        summary,detail,paths,merge=audit(dict(z,case=z["delivery"]["case"],stats=z["delivery"]["search"]),data(f))
        if z["route"]=="thermal":
            assert summary["matches"]==384
        if z["route"]=="additive":
            # Offline reference ordering per source, not a claim that 768 items were consumed.
            assert summary["matches"]==768
            assert sum(r["duplicate"] for r in merge)+len(z["trace"]["replay"])==len(merge)
            write(OUT/"merge_order.csv",merge)
        metrics.append(summary);details[t]=detail
        records.extend(dict(tag=t,**r) for r in paths)
    write(OUT/"path_audit.csv",metrics)
    write(OUT/"path_order.csv",records)
    dump(OUT/"path_details.json",details)
    print([(m["tag"],m["matches"],m["unique_replays"]) for m in metrics])

if __name__=="__main__":main()

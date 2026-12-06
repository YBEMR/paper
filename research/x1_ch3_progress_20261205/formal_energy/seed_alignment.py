"""Recover per-seed paired outputs when certificate deduplication coalesced identities."""
import subprocess
from formal import *
from tables import load
def run(tag):
    rows=[]
    for c in DESIGN["cases"]:
        if not c["plant"].endswith("-"+tag):continue
        r=load(c["id"])
        if not r["history"]["safe"]:continue
        a=r["methods"]["Proposed"];b=r["methods"]["Reference-objective"];cert=r["certificates"]
        plant,entry,ini,h,j,H=setup(c)
        assert a["seeds_for_joint"]==b["seeds_for_joint"]
        for key in a["seeds_for_joint"]:
            row={"case":c["id"],"seed":key,"seed_J":cert[key]["J"]}
            for label,arm in [("thermal",a),("reference",b)]:
                k=next((e["id"] for e in arm["events"] if e["stage"]=="joint" and e["origin"]==key),None)
                if k is None:
                    p=np.array(r["plans"][key],np.int64)
                    L=x.cm.ledger(j,p,H,entry)
                    trace=None
                    if label=="thermal":
                        _,tr=x.cm.evaluate(c["plant"],L,ini)
                        trace=plant.beta*tr
                    k=x.schedule_hash(x.retime(j,p,H,entry,L,trace))
                assert k in {e["id"] for e in arm["events"]} and cert[k]["mapping"]==cert[key]["mapping"]
                row[label+"_plan"]=k
                row[label+"_J"]=min(cert[k]["J"],row["seed_J"]) if cert[k]["safe"] else row["seed_J"]
            row["saving_pct"]=100*(row["reference_J"]-row["thermal_J"])/row["reference_J"]
            rows.append(row)
    return rows
if __name__=="__main__":
    if len(sys.argv)>1:
        print(json.dumps(run(sys.argv[1])))
    else:
        from tables import save_csv
        rows=[]
        for tag in ("E0","EA","EB"):
            result=subprocess.run([sys.executable,"-X","utf8",__file__,tag],capture_output=True,text=True)
            if result.returncode:raise RuntimeError(result.stderr)
            rows.extend(json.loads(result.stdout))
        save_csv("same_seed.csv",rows)

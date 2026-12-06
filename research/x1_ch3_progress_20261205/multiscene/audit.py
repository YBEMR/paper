"""Verify distinct winners against an independent event-by-event matrix integral."""
import json
import csv
import subprocess
import sys
from types import SimpleNamespace
from experiment import HERE, OUT, DESIGN, four, formal, np, read, x
import base64
sys.path.insert(0,str(HERE.parent/"prefinal_quality"))
from audit_energy import Audit


def main(name):
    r=read(OUT/(name+".json.gz"))
    c=r["case"]
    if "profile" in c:
        plant,entry,ini,h=x.plant_entry(c)
        if c["history_period"] is None:
            entry=np.asarray(x.cm.old["pair"])
            ini=plant.idle(entry)
        plant=four.activate(c["profile"])
        x.cm.matrices=x.px.matrices=plant.mat
        j,H=four.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
    else:
        plant,entry,ini,h,j,H=formal.setup(c)
    assert x.schedule_hash(j)==r["jobs_hash"] and H==r["H_ticks"]
    assert np.allclose(ini,r["initial_rise_K"]) and np.array_equal(entry,r["entry"])
    assert h["safe"]==r["history"]["safe"]
    checker=Audit(SimpleNamespace(j=j,H=H,entry=entry,ini=ini,plant=plant))
    errors=[]
    for key,blob in r["winner_modes_times"].items():
        data=np.frombuffer(base64.b64decode(blob),dtype="<u2").astype(np.int64).reshape(-1,3)
        p=np.column_stack((data[:,0],j[:,0]+data[:,1],j[:,0]+data[:,1]+data[:,2]))
        assert x.schedule_hash(p)==key
        v=r["certificates"][key]
        errors.append(checker.check(p,v))
        cross=[int(np.sum((j[:,0]<t)&(p[:,2]+2>t))) for t in
               np.arange(1,len(c["counts"]))*c["scene_s"]*10000]
        assert v["cross_per_boundary"]==cross
    for arm,m in r["methods"].items():
        keys=[e["id"] for e in m["events"]]
        assert len(set(keys))==len(keys)==m["certs"] and len(keys)<=(44 if arm.startswith("Quality40") else 24)
        feasible=[k for k in keys if r["certificates"][k]["safe"]]
        best=min(feasible,key=lambda k:(r["certificates"][k]["J"],k),default=None)
        assert best==m["winner"]
        for e in m["events"]:
            if e["stage"]=="joint":
                assert r["certificates"][e["id"]]["mapping"]==r["certificates"][e["origin"]]["mapping"]
    dest=HERE/"checks"
    dest.mkdir(exist_ok=True)
    (dest/(name+".json")).write_text(json.dumps(dict(case=name,methods=len(r["methods"]),winners=len(errors),
          max_energy_error_J=max(errors,default=0.)),indent=2)+"\n")


if __name__=="__main__":
    if sys.argv[1] in ("--all","--summarize"):
        rows=[]
        for length in DESIGN["lengths"]:
            for profile in DESIGN["profiles"]:
                name=f"{profile}_{length}"
                if sys.argv[1]=="--all":
                    subprocess.run([sys.executable,__file__,name],check=True)
                rows.append(json.loads((HERE/"checks"/(name+".json")).read_text()))
        with (HERE/"audit.csv").open("w",newline="") as out:
            writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        main(sys.argv[1])

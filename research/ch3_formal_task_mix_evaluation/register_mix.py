"""Register exact input bytes for the solver and the separate unmodified neutral regression."""
import csv
import io
import json
from audit_input_order import HERE, ORIGINAL, REG, RUNNER_BASE, PERCENT, git, sha, save_csv, save_json, main as check_slots

def obj(base, pct, path):
    body=path.read_bytes()
    rows=list(csv.DictReader(io.StringIO(body.decode())))
    traffic=[(r["stream"],r["kind"],r["release_tick"],r["deadline_tick"]) for r in rows]
    digest=sha(json.dumps(traffic,separators=(",",":")).encode())
    return dict(base,case=base["case"]+(f"_A{pct}" if pct else ""),mix_pct=pct,input=path.name,
                input_sha256=sha(body),traffic_sha256=digest,requests=len(rows),over_1280=len(rows)>1280)

def main():
    check_slots()
    bases=json.loads(git("show",ORIGINAL+":"+REG+"cases.json"))["cases"]
    files=HERE/"inputs/inputs"
    cases=[obj(b,p,files/f'{b["id"]}_A{p}.csv') for b in bases for p in PERCENT]
    save_json("inputs/cases.json",dict(cases=cases))
    base=dict(case="NEUTRAL_LL_T35",id="NEUTRAL",index=-1,group="neutral",word="LL",windows=2,
              ambient=35,horizon_ticks=23010,light=2,heavy=0)
    data=git("show",RUNNER_BASE+":research/ch3_formal_load_evaluation/inputs/inputs/NEUTRAL_LL_T35.csv")
    neutral=[]
    for pct in (0,*PERCENT):
        rows=list(csv.DictReader(io.StringIO(data.decode())))
        for i,r in enumerate(rows):
            k=i%60
            if pct:r["kind"]="A" if (k+1)*pct//100>k*pct//100 else "B"
        path=files/f"NEUTRAL_A{pct}.csv"
        digest=save_csv(path.relative_to(HERE),rows)
        if not pct:assert digest==sha(data)
        neutral.append(obj(base,pct,path))
    save_json("inputs/neutral.json",dict(cases=neutral))

if __name__=="__main__":
    main()

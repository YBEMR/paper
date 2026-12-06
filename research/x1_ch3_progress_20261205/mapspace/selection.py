"""Evaluate the prespecified dimension-specific adoption criteria."""
import json
from statistics import mean
import sys
from trials import CFG,HERE,read


def stats(cases,arm,dim):
    gains=[];coverage_loss=0
    for cid in cases:
        base=read(cid,"Base")
        if len(base["case"]["counts"][0])!=dim:continue
        other=read(cid,arm)
        assert base["jobs_hash"]==other["jobs_hash"]
        if base["winner"] and not other["winner"]:coverage_loss+=1
        if base["winner"] and other["winner"]:gains.append(100*(base["J"]-other["J"])/base["J"])
    avg=mean(gains);worst=min(gains)
    return dict(paired=len(gains),mean_pct=avg,worst_pct=worst,wins=sum(g>.0001 for g in gains),
                ties=sum(abs(g)<=.0001 for g in gains),losses=sum(g<-.0001 for g in gains),coverage_loss=coverage_loss,
                pass_energy=not coverage_loss and avg>=.05 and worst>=-.5 and any(g>.0001 for g in gains))


def main(stage):
    if stage=="discovery":
        records={arm:{str(d):stats(CFG[stage],arm,d) for d in (2,4)} for arm in CFG["arms"]}
        eligible=[arm for arm,v in records.items() if all(x["pass_energy"] for x in v.values())]
        finalist=max(eligible or CFG["arms"],key=lambda a:mean(x["mean_pct"] for x in records[a].values()))
        dest="selection.json"
        result=dict(discovery=records,eligible=eligible,finalist=finalist)
    else:
        selection=json.loads((HERE/"selection.json").read_text())
        finalist=selection["finalist"];dest="decision.json"
        checks={str(d):stats(CFG[stage],finalist,d) for d in (2,4)}
        result=dict(finalist=finalist,holdout=checks,joint_energy_pass=finalist in selection["eligible"] and all(s["pass_energy"] for s in checks.values()))
    (HERE/dest).write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":main(sys.argv[1])

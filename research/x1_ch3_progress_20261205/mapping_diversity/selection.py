"""Lock selection on discovery cases before evaluating the held-out streams."""
import itertools
import json
import sys
from statistics import mean
from experiment import CFG,HERE,SINGLES


def read(stage,cid):
    import gzip
    p=HERE/"results"/stage/(cid+".json.gz")
    return json.loads(gzip.decompress(p.read_bytes()))


def value(record,name):
    key=record["arms"][name]["winner"]
    return record["certs"][key]["J"] if key else None


def compare(name,stage,cases):
    gains=[];lost=0;new=0
    for cid in cases:
        base=read("validation" if stage=="validation" else "singles",cid)
        if len(base["case"]["counts"][0])!=4:continue
        rec=base if name in base["arms"] else read(stage,cid)
        a=value(base,"Base");b=value(rec,name)
        lost+=int(a is not None and b is None);new+=int(b is not None and a is None)
        if a and b:gains.append(100*(a-b)/a)
    return dict(mean=mean(gains) if gains else None,worst=min(gains,default=None),wins=sum(g>.0001 for g in gains),
                substantial=sum(g>=.05 for g in gains),loss_of_safety=lost,new_safe=new,paired=len(gains))


def good(s):
    return not s["loss_of_safety"] and s["mean"]>=.05 and s["wins"]>=2 and s["worst"]>=-.5


def dump(dest,obj):
    (HERE/dest).write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n",encoding="utf8")


def main(step):
    path=HERE/"selection.json"
    if step=="components":
        stats={a:compare(a,"singles",CFG["discovery"]) for a in SINGLES if a!="Base"}
        supported=[k for k,v in stats.items() if not v["loss_of_safety"] and v["mean"]>0 and v["substantial"]]
        flow=sorted(set(supported)&{"Cap2","Unique","Hybrid"},key=lambda a:(-stats[a]["mean"],a))
        parts=([flow[0]] if flow else [])+[x for x in ("Local","Potential") if x in supported]
        combo={}
        for n in range(2,len(parts)+1):
            for subset in itertools.combinations(parts,n):
                rule=next((SINGLES[s][1] for s in subset if SINGLES[s][1]!="energy"),"energy")
                combo["+".join(subset)]=["Local" in subset,rule,"Potential" in subset]
        # Test the potential predictor explicitly after candidate diversification
        # when few different mappings made its isolated effect unidentifiable.
        substrate=flow[0] if flow else "Unique"
        combo.setdefault(substrate+"+Potential",[False,SINGLES[substrate][1],True])
        dump("selection.json",dict(components=stats,supported=supported,combo=combo))
    elif step=="finalist":
        result=json.loads(path.read_text())
        stats=dict(result["components"])
        stats.update({a:compare(a,"combo",CFG["discovery"]) for a in result["combo"]})
        eligible=[a for a,s in stats.items() if good(s)]
        winner=min(eligible or list(stats),key=lambda a:(-stats[a]["mean"],len(a.split("+")),a))
        all_rules=dict(SINGLES,**result["combo"])
        constituents=winner.split("+")
        result.update(discovery=stats,eligible=eligible,finalist=winner,
                      validation={a:all_rules[a] for a in dict.fromkeys(["Base",*constituents,winner])})
        dump("selection.json",result)
    else:
        result=json.loads(path.read_text())
        stats={a:compare(a,"validation",CFG["validation"]) for a in result["validation"] if a!="Base"}
        winner=result["finalist"]
        adopt=winner in result["eligible"] and good(stats[winner])
        dump("decision.json",dict(finalist=winner,validation=stats,adopt_for_four=adopt,
                                  two_class_policy="Base"))


if __name__=="__main__":main(sys.argv[1])

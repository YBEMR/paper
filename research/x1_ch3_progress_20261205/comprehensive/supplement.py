"""Run the matched ordinary search, size/mix controls and the ambient/history cross-check."""
from experiment import BASE, CFG, OUT, formal, run, save


def cases():
    for c in formal.DESIGN["cases"]:
        if c["suite"]=="primary" or c["id"]=="D1_25":
            for rep, seed in enumerate(CFG["settings"]["ordinary_seeds"],1):
                yield c,"Random",dict(repetition=rep,seed=seed)
    for seconds in (2,8):
        c=dict(BASE,id=f"size{seconds}",scene_s=seconds)
        for arm in ("Proposed","Zhou-based","Reference-objective"):
            yield c,arm,{}
    for rate in ((60,100),(100,60)):
        c=dict(BASE,id=f"mix{rate[0]}",counts=[rate,rate])
        for arm in ("Proposed","Zhou-based","Reference-objective"):
            yield c,arm,{}
    for amb, hist, cap in [(25,None,80),(40,None,80),(35,None,49.6),(35,None,50),(35,2600,80),
                            (25,2600,80),(40,2600,80)]:
        c=dict(BASE,history_period=hist)
        arms=("Proposed","Reference-objective","Reference-rank","Zhou-based") if amb!=35 and hist else ("Zhou-based",)
        for arm in arms:
            yield c,arm,dict(ambient=amb,limit=cap)


if __name__=="__main__":
    for c,arm,opts in cases():
        tag="_".join(map(str,[c["id"],c["history_period"],opts.get("ambient",35),opts.get("limit",80),arm,opts.get("repetition",1)]))
        dest=OUT/(tag+".json.gz")
        if not dest.exists():
            r=run(c,arm,**opts)
            save(dest,r)
            print(tag,r["certificate"].get("J"),flush=True)

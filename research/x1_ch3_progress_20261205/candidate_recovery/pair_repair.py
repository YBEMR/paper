"""Two unpriced probes first, then retain coverage while testing the hotspot surrogate."""
from time import perf_counter
from runtime import CFG,HERE,np,x,read,source,setup,write
from recovery import recover

def main():
    from recovery import reconstruct
    for cid,limits in CFG["thermal"].items():
        old=read(source(cid))
        context=setup(old["case"])
        seeds=reconstruct(old,context)
        for limit in limits:
            path=HERE/"results"/f"thermal_{cid}_{limit}.json.gz"
            if not path.exists():
                raise RuntimeError("Complete the thermal controls first")
            r=read(path)
            if "Hybrid" in r["arms"]:
                continue
            if r["arms"]["Frozen"]["status"]=="invalid_history":
                hybrid=dict(r["arms"]["Frozen"])
            else:
                hybrid=recover(old["case"],seeds,context,limit,"Hybrid",perf_counter())
            r["arms"]["Hybrid"]=hybrid
            write(path,r)
            print(cid,limit,hybrid["status"],hybrid["certificates"].get(hybrid["winner"],{}).get("J"),flush=True)

if __name__=="__main__":
    main()

"""Time one warm fixed-mapping sweep on the same archived schedule."""
import base64
from time import perf_counter

from tables import indexed, write
from runner import source_variant, study
from fine import retiming


def run():
    from synthesis.worker import formal,x,np
    receipts={tag:d for tag,_,d in indexed() if tag in ("D1_25","PHHI@49.6")}
    rows=[]
    functions={"Native":x.retime,**{a:retiming(a,source_variant) for a in ("Grid2","Grid5","Grid10")}}
    for tag,d in receipts.items():
        c=study.condition(tag)
        plant,entry,ini,_,jobs,H=formal.setup(c)
        assert x.schedule_hash(jobs)==d["jobs_hash"]
        raw=np.frombuffer(base64.b64decode(d["packed_u16le"]),dtype="<u2").reshape(-1,3).astype(np.int64)
        p=np.column_stack((raw[:,0],jobs[:,0]+raw[:,1],jobs[:,0]+raw[:,1]+raw[:,2]))
        assert x.schedule_hash(p)==d["winner"]
        L=x.cm.ledger(jobs,p,H,entry)
        _,tr=x.cm.evaluate(c["plant"],L,ini)
        tr=tr*plant.beta
        for f in functions.values():
            f(jobs,p,H,entry,L,tr)  # Warm each implementation before measurement.
        names=list(functions)
        for rep in range(1,4):
            for arm in names[rep-1:]+names[:rep-1]:
                t=perf_counter()
                q=functions[arm](jobs,p,H,entry,L,tr)
                elapsed=perf_counter()-t
                assert np.array_equal(p[:,0]>=8,q[:,0]>=8)
                rows.append(dict(tag=tag,arm=arm,rep=rep,seconds=elapsed,base_winner=d["winner"],proposal=x.schedule_hash(q)))
    write("grid_cost.csv",rows)


if __name__=="__main__":
    run()

"""Independent continuous certificate for one existing workload and receipt."""

import numpy as np

from physics import OUT, Plant
from screen import representative,stock
from cross_validation import Replay,decode,model_data,phase_book,save
from thermal import verify_schedule


def main():
    pair,mode,flow="frozen","maxn","mix_forward"
    platform=model_data(pair,"uniform",mode,"1")[2]["frozen"]
    phases=phase_book(pair,mode)[flow]
    rp=Replay(platform,phases)
    recipe=next(iter(stock()[pair,mode,flow]))
    plan=rp.make(decode(recipe))
    rows=[]
    samples=[]
    for role,config in representative().items():
        law=Plant(platform,config,mode,35)
        led=law.slices(rp,plan,0,16.3)
        _,quality,_,_,wave=law.qualify(led,trace=True)
        diff=law.independent(led)
        assert diff["independent"]==quality["status"]
        assert abs(diff["independent_energy_j"]-quality["energy_j"])<2e-6
        _,pre,_,_,_=law.qualify(law.slices(rp,plan,0,8))
        _,post,_,_,_=law.qualify(law.slices(rp,plan,8,16.3))
        context=dict(pair=pair,mode=mode,flow=flow,role=role,model=config.name,ambient_C=35,recipe=recipe)
        rows.append(context|quality|diff|dict(slack_s=verify_schedule(plan,deadline_relevant=False),
            reset_hot_c=max(pre["hot_hi_c"],post["hot_hi_c"])))
        t,v=wave
        for tm in np.r_[np.arange(0,16.01,.05),16.3]:
            y=v[np.argmin(abs(t-tm))]
            samples.append(context|dict(time_s=tm,gpu=y[1],dla=y[2],plate=y[4]))
    save(OUT/"single_receipt_certificate.csv",rows)
    save(OUT/"trajectories_single_receipt.csv.gz",samples)
    print("Independently certified single receipt",len(rows))


if __name__=="__main__":
    main()

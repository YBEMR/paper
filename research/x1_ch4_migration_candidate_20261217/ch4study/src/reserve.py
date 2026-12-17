"""Post-hoc stability check on alternate_8@52.9, timed separately from original panel.
Compare current estimator to retaining the first warmed retiming sample.
Evaluates the two early-trigger arms under 3 s in reversed paired order.
"""
from pathlib import Path
import sys,os
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'src'))
import worker
b=worker.budget4
costs=b.costs
def keep_first(observations,count,width,warm,cert_times,tune_times,options):
    cert,tune=costs(observations,count,width,warm,cert_times,tune_times,options)
    if warm and tune_times:
        tune=max(tune,tune_times[0])
    return cert,tune
solve=b.solve
def switched(case,methods,menu_builder,*,arm,**kwargs):
    b.costs=keep_first if arm.endswith('_max') else costs
    return solve(case,methods,menu_builder,arm=arm,**kwargs)
if __name__=='__main__':
    b.solve=switched
    order=['legacy_early','legacy_early_max','protected_current','protected_current_max']
    for arm in order[1::2]:b.ARMS[arm]=b.ARMS[arm[:-4]]
    items=[('full','PLLI',0,0)]
    for rep in range(1,5):
        seq=order if rep<=2 else order[2:]+order[:2]
        for a in seq[::1 if rep%2 else -1]:
            items.append((a,'alternate_8@52.9',3000,rep))
    out=R/'reserve'
    out.mkdir(exist_ok=True)
    worker.run(items,out)

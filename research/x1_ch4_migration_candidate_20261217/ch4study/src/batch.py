"""Reproduce the 109 complete runs, then the paired soft-budget trials."""
from pathlib import Path
import collections,sys,subprocess,concurrent.futures,json,os
R=Path(__file__).resolve().parents[1]
F=json.loads((R/'check/frozen_profile.json').read_text())
C=json.loads((R.parent/'pilot/algorithm/cases.json').read_text())
OUT=R/os.environ.get("OUT4","out")
(R/'logs').mkdir(exist_ok=True)
def profile(t):
    c=C[t]; k=len(c['counts'][0])
    return k,c.get('profile',c['plant'].split('-')[-1]),c['limit_C'] if k==4 else None

def work(spec):
    label,items=spec
    with (R/'logs'/(label+'.log')).open('w') as log:
        sub=subprocess.run([sys.executable,'-I','-S','-B',str(R/'src/worker.py'),json.dumps(items)],
                            stdout=log,stderr=subprocess.STDOUT)
    print(label,sub.returncode,len(items),flush=True)
    return sub.returncode

def full():
    catalog=json.loads((R/'refs/old4.json').read_text())
    assert len(catalog)==109
    groups=collections.defaultdict(list)
    for t in catalog:
        if not (OUT/f'full--{t}--0--1.json.gz').exists():
            groups[profile(t)].append(t)
    jobs=[]
    for p,tags in groups.items():
        tags.sort(key=lambda t:-len(C[t]['counts']))
        k=(len(tags)+14)//15
        for i in range(k):
            jobs.append(('full_'+tags[i],[('full',tag,0,1) for tag in tags[i::k]]))
    return sorted(jobs,key=lambda j:-len(j[1]))

ARMS=['legacy_wait','legacy_early','complement_wait','protected_current','order_only','slot_only','zero_price']
def soft():
    f=F['confirmation']
    groups=collections.defaultdict(list)
    for t in f['holdout']+f['failure_control']:
        groups[profile(t)].append(t)
    for profile_id,(pr,tags) in enumerate(groups.items()):
        anchor='PLLI' if pr[0]==2 else 'steady'
        items=[('full',anchor,0,0)]
        for rep in (1,2):
            seq=1 if rep==1 else -1
            for b in f['soft_budgets_s'][::seq]:
                for t in tags[::seq]:
                    i=(tags.index(t)+profile_id+f['soft_budgets_s'].index(b))%len(ARMS)
                    for a in (ARMS[i:]+ARMS[:i])[::seq]:
                        items.append((a,t,round(1000*b),rep))
        yield ('soft_'+anchor,items)

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='full':
        with concurrent.futures.ThreadPoolExecutor(7) as pool:
            sys.exit(int(any(list(pool.map(work,full())))))
    elif mode=='soft':
        sys.exit(int(any([work(s) for s in soft()])))
    else:raise ValueError(mode)

import os,runpy
from pathlib import Path
base=runpy.run_path(str(Path(os.environ['EF'])/'protocol.py'))
globals().update({k:v for k,v in base.items()if not k.startswith('_')})
def stamp(c):
    return tuple(sorted(tuple(z)for z in c['counts'][:2]))
prior=[x['case']for x in json.loads((state/'manifest.json').read_bytes()).values()]
used={stamp(c)for c in list(cases.values())+list(prev['cases'].values())+prior}
rng=random.Random(20261226283)
panel={}
for i in range(1,51):
    while True:
        a,b=rng.sample(grid(2),2)
        c=dict(cases['C2_128_19_01'],counts=[list(a),list(b)])
        if stamp(c)not in used:break
    used.add(stamp(c))
    for d in [21,23,25]:
        t=f'V{d}_{i:02d}'
        panel[t]=dict(c,id=t,deadline_ms=d)
assert len(panel)==150
cases.update(panel)
tags=sorted(panel,key=rank)
assert len(set(map(key,cases.values())))==2300
if __name__=='__main__':
    f=P/'focus.json';body=canon(panel)+'\n'
    if f.exists():assert f.read_text()==body
    else:f.write_text(body)

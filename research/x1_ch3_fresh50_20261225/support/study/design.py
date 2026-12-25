import json,random,itertools,csv,hashlib
from pathlib import Path
D=Path(__file__).resolve().parent;R=D.parent
C=json.load(open(R/'cases.json'))
seed=20261225
old=[t for t in C if t[0] in 'DL' or t[0]=='S']
assert len(old)==480
def newsets():
    rng=random.Random(seed)
    hold={}
    for k in [2,4]:
        for n in ([2,5,8] if k==2 else [2,5]):
            proto='L%d_120_01'%k
            ref=C[proto]
            if k==2:opts=[(x,120-x) for x in range(36,85,6)]
            else:opts=[tuple(12*i for i in a) for a in itertools.product(range(1,5),repeat=4) if sum(a)==10]
            seen={tuple(map(tuple,c['counts'])) for c in C.values() if len(c['counts'])==n}
            for i in range(1,13):
                while True:
                    seq=[rng.choice(opts)]
                    for _ in range(n-1):seq.append(rng.choice([a for a in opts if a!=seq[-1]]))
                    if tuple(seq) not in seen:break
                seen.add(tuple(seq))
                name='V%d_%d_%02d'%(k,n,i)
                hold[name]=dict(ref,id=name,counts=list(map(list,seq)))
    return hold
def hotsets():
    hot={}
    for start,duration,h,l in itertools.product(['L2_120_01','L2_160_03','L2_160_11','L2_160_09'],[1,5],[260,300],[70,72,73,74,75,80]):
        tag=f'T_{start}_{duration}_{h}_{l}'
        hot[tag]=dict(C[start],id=tag,scene_s=duration,history_period=h*10,limit_C=l)
    for i,l in [(7,72.63),(9,74.14),(11,72.78)]:
        tag='P_%02d'%i
        hot[tag]=dict(C['L2_160_%02d'%i],id=tag,limit_C=l)
    return hot
V=newsets();T=hotsets()
bench=[f'V{k}_{n}_{i:02d}' for k,n in [(2,2),(4,2),(2,5),(4,5),(2,8)] for i in (1,4,7,10)]+['L2_160_%02d'%i for i in [2,7,11,25]]
if __name__=='__main__':
    assert len(V)==60 and len(T)==99 and len(bench)==24
    (D/'cases_new.json').write_text(json.dumps(dict(holdout=V,stress=T,timing=bench),sort_keys=True,indent=1))

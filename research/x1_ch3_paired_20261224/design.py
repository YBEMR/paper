"""Design frozen before running the new cases. Python 3.12."""
import json, random, itertools, hashlib, pathlib
ROOT=pathlib.Path(__file__).parent
def design():
    cases={}; labels=[]
    def add(tag,counts,d=35,s=1,h=2600,amb=35,limit=80,tail=40):
        c=dict(id=tag,counts=counts,plant='P0-S-E0',scene_s=s,entry_clock='history_pair',
               history_period=h,deadline_ms=d,tail_ms=tail,ambient_C=amb,limit_C=limit)
        if len(counts[0])==4:c['profile']='central'
        cases[tag]=c
        return tag
    def panel(section,point,tag,i=0):labels.append([section,point,i,tag])
    for k in [2,4]:
        grid=[(p,20-p) for p in range(6,15)] if k==2 else [tuple(2*i for i in v) for v in itertools.product(range(1,5),repeat=4) if sum(v)==10]
        rng=random.Random(2026122400+k)
        pairs=rng.sample(list(itertools.permutations(grid,2)),30)
        def convert(ps,n):return [[a*n//20 for a in p] for p in ps]
        for i,ps in enumerate(pairs,1):
            for n in (80,120,160):
                tag=add(f'L{k}_{n}_{i:02d}',convert(ps,n))
                panel('E1',f'{k}k_{n}',tag,i)
                if n==120:
                    panel('E2',f'{k}k_35',tag,i)
                    for d in (19,25):
                        panel('E2',f'{k}k_{d}',add(f'D{k}_{d}_{i:02d}',convert(ps,n),d),i)
                    if k==2:
                        more=list(ps)
                        panel('E5','S2',tag,i)
                        for step in range(3,9):
                            more.append(rng.choice([p for p in grid if p!=more[-1]]))
                            panel('E5',f'S{step}',add(f'S{step}_{i:02d}',convert(more,120)),i)
                if n==120 or (n==160 and k==2):panel('E4',f'{k}k_{n}',tag,i)
    high=[[88,72]]*2
    for h in [None,2600]:
        for amb in (25,30,35,40):
            panel('E3a',('idle' if not h else 'warm')+str(amb),add('A%d_%d'%(h or 0,amb),high,s=5,h=h,amb=amb,tail=35))
    for sec in [5,10]:
        for cap in range(70,81,2):
            tag='A2600_35' if (cap==80 and sec==5) else add(f'H{sec}_{cap}',high,s=sec,limit=cap,tail=35)
            panel('E3c',f'{sec}s_{cap}',tag)
    for level in [None,3500,2800,2600,2350]:
        tag='A2600_35' if level==2600 else 'A0_35' if not level else add(f'B{level}',high,s=5,h=level,tail=35)
        panel('E3b',str(level or 0),tag)
    assert len(cases)==502
    return cases,labels
if __name__=="__main__":
    for name,data in zip(['cases','panels'],design()):
        b=(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n').encode()
        (ROOT/(name+'.json')).write_bytes(b)
        print(name,len(data),hashlib.sha256(b).hexdigest())

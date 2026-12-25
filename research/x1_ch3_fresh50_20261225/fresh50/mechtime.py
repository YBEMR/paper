"""Paired, warmed three-way Latin rotations. Match the independent winner hash to the mechanism run."""
from pathlib import Path
import sys,csv
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from monitor import D,load
import mpf as mp
from mpf import *
def measure(k):
    launch(k)
    names=['Both','First','NoLocal']
    warm=json.load(open(ROOT/'cases.json'))[f'L{k}_120_01']
    for a in names:solve(warm,a)
    rng=random.Random(121246+k)
    ts=sorted(t for t in ablate if t.startswith(f'F{k}_'));rng.shuffle(ts)
    path=P/'tables'/f'cpu{k}.csv'
    rows=[]
    if path.exists():
        rows=list(csv.DictReader(open(path)))
    done={(v['tag'],v['arm'],int(v['rep']))for v in rows}
    tf=open(path,'a',newline='')
    w=csv.writer(tf)
    if not rows:w.writerow(['tag','arm','rep','order','winner','cpu','wall','local','checks','tuned'])
    start=time.perf_counter()
    for i,t in enumerate(ts):
        z=load(D/'Ablation'/(t+'.gz'))
        order=list(names);rng.shuffle(order)
        for j in range(3):
            for h in range(3):
                a=order[(h+j)%3]
                if (t,a,j+1)in done:continue
                v=solve(main[t],a)
                other=z['Replay'if a=='Both'else a]
                assert v['winner']==other['winner'] and v['status']==other['status'],(t,a,v['status'],other['status'])
                if v['winner']:assert abs(v['cert']['J']-other['cert']['J'])<1e-7
                w.writerow([t,a,j+1,h+1,v['winner'],v['cpu'],v['wall'],v.get('local',0),v.get('checks',0),v.get('tuned',0)])
                tf.flush()
        if i%5==4:print(i+1,len(ts),time.perf_counter()-start,flush=True)
    tf.close()
if __name__=='__main__':measure(int(sys.argv[1]))

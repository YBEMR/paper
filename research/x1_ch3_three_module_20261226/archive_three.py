"""One unaltered schedule payload and three timing records per input and arm."""
import sys,json,gzip,lzma,csv,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ROOT,W,ARMS,order,cases,path,batches,series,lane
REPS=range(3)
def parts():
    for b,group in batches.items():
        for label in sorted({series(t) for t in group}):
            tags=sorted(t for t in group if series(t)==label)
            size=343 if b=='grid2401' else 10 if label.startswith('L8') else 25 if len(cases[tags[0]]['counts'][0])==4 else 50
            for i in range(0,len(tags),size):
                yield ROOT/'raw'/f'{b}_{label}_{1+i//size}.jsonl.xz',tags[i:i+size]

def load(t):
    cpu=int((W/(t+'.done')).read_text())
    calls=[];outputs={}
    for a in ARMS:
        z=json.loads(gzip.decompress(path(t,a).read_bytes()))
        assert (z['tag'],z['arm'],z['cpu'])==(t,a,cpu)
        outputs[a]=z['data']
        calls.extend(dict(arm=a,**q) for q in z['calls'])
    return dict(tag=t,cpu=cpu,calls=sorted(calls,key=lambda q:(q['round'],q['position'])),outputs=outputs)

def read(p,tags):
    with lzma.open(p,'rt') as f:
        for t,line in zip(tags,f,strict=True):
            q=json.loads(line)
            assert q['tag']==t and q['cpu']>=0 and tuple(q['outputs'])==ARMS
            assert [(u['round'],u['position'],u['arm']) for u in q['calls']]==[
                (r+1,i,a) for r in REPS for i,a in enumerate(order(t,r),1)]
            assert all(sorted(u['position'] for u in q['calls'] if u['arm']==a)==[1,2,3] for a in ARMS)
            yield t,q

def records():
    for p,tags in parts():
        yield from read(p,tags)

def write(name,rows,fields=None):
    dest=ROOT/'tables'/name
    dest.parent.mkdir(exist_ok=True)
    rows=iter(rows)
    first=next(rows,None)
    with (lzma.open(dest,'wt',preset=4,newline='') if name.endswith('.xz') else dest.open('w',newline='')) as f:
        w=csv.DictWriter(f,fields or list(first),lineterminator='\n')
        w.writeheader()
        if first is not None:w.writerow(first)
        w.writerows(rows)

def main():
    assert (ROOT/'design.sha256').read_bytes()==(W/'started.sha256').read_bytes()
    (ROOT/'raw').mkdir(exist_ok=True)
    pending=dict(parts());seen=set()
    while pending:
        ready=[p for p,v in pending.items() if all((W/(t+'.done')).exists() for t in v)]
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(pending))
            time.sleep(5)
        for p in ready:
            tags=pending.pop(p)
            if not p.exists():
                tmp=p.with_suffix('.tmp')
                with lzma.open(tmp,'wt',preset=4) as f:
                    for t in tags:
                        f.write(json.dumps(load(t),separators=(',',':'),allow_nan=False)+'\n')
                tmp.replace(p)
            for t,q in read(p,tags):
                assert t not in seen and q==load(t)
                seen.add(t)
            print(p.name,p.stat().st_size,len(seen),flush=True)
    assert seen==set(cases)
    print('PASS packed',len(seen),9*len(seen))

if __name__=='__main__':main()

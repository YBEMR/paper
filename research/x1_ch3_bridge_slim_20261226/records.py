"""Losslessly pack one input per line. Readers also verify the crossover order."""
import sys, json, lzma, csv, collections, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design_slim import P,W,ARMS,REPS,cases,order,load,file,batches,series,key,dim

def parts():
    for g,block in batches.items():
        for s in sorted({series(t) for t in block}):
            tags=sorted(t for t in block if series(t)==s)
            stride=343 if g=='grid2401' else (25 if s.startswith('L8') else 50)
            for a in range(0,len(tags),stride):
                yield P/'raw'/f'{g}_{s}_{1+a//stride}.jsonl.xz',tags[a:a+stride]

def read(path,tags):
    with lzma.open(path,'rt') as f:
        for t,line in zip(tags,f,strict=True):
            q=json.loads(line)
            assert q['tag']==t and q['cpu']>=0 and set(q['outputs'])==set(ARMS)
            assert [(u['trial'],u['position'],u['arm'])for u in q['calls']]==[
                (r+1,i,a) for r in REPS for i,a in enumerate(order(t,r),1)]
            for a in ARMS:
                assert sorted(u['position']for u in q['calls']if u['arm']==a)==[1,2,3]
            yield t,q

def records():
    for p,tags in parts():
        yield from read(p,tags)

def compressed(name,rows):
    rows=iter(rows)
    first=next(rows)
    target=P/'tables'/name
    target.parent.mkdir(exist_ok=True)
    with lzma.open(target,'wt',preset=4,newline='') as f:
        w=csv.DictWriter(f,list(first),lineterminator='\n')
        w.writeheader()
        w.writerow(first)
        w.writerows(rows)

def pack(p,tags):
    if not p.exists():
        temp=p.with_suffix('.tmp')
        with lzma.open(temp,'wt',preset=4) as f:
            for t in tags:
                f.write(json.dumps(load(t),separators=(',',':'),allow_nan=False)+'\n')
        temp.replace(p)
    for t,q in read(p,tags):
        assert q==load(t) and q['cpu']==int((W/('owner-'+t)).read_text())

def main():
    assert (P/'design.sha256').read_bytes()==(W/'run.sha256').read_bytes()
    (P/'raw').mkdir(exist_ok=True)
    pending=dict(parts())
    while pending:
        ready=[p for p,tags in pending.items() if all(file(t).exists() for t in tags)]
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(pending))
            time.sleep(6)
            continue
        for p in ready:
            pack(p,pending.pop(p))
            print('packed',p.name,p.stat().st_size,flush=True)
    events=collections.Counter()
    for p in W.glob('w*-*.log'):
        cpu,k=map(int,p.stem[1:].split('-'))
        for line in p.read_text().splitlines():
            if line.startswith('done '):
                t=line.split()[1]
                assert k==dim(t) and cpu==int((W/('owner-'+t)).read_text())
                events[t]+=1
    assert events==dict.fromkeys(cases,1)
    print('PASS packed',len(events),len(list(parts())))
if __name__=='__main__':main()

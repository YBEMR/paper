"""Fixed inputs, independently randomized orders, hash and I/O helpers."""
import os, sys, csv, json, hashlib, gzip, random, lzma
from pathlib import Path
P=Path(__file__).resolve().parent
OLD=Path(os.environ.get('OLD',P.parent/'x1_ch3_mechanism_heat_20261225')).resolve()
sys.path.insert(0,str(OLD))
import design as origin
D=Path(os.environ.get('WORK',P/'scratch')).resolve()
T=P/'tables'
T.mkdir(exist_ok=True)

def check():
    origin.check()
    for line in (P/'previous.sha256').read_text().splitlines():
        h,n=line.split('  ')
        assert origin.digest(OLD/n)==h,n

def read_csv(f):
    with (lzma.open if f.suffix=='.xz' else open)(f,'rt',newline='',encoding='utf8') as stream:
        return list(csv.DictReader(stream))

def write(name,rows):
    assert rows
    with (lzma.open if name.endswith('.xz') else open)(T/name,'wt',encoding='utf8',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def filename(job):
    k,g,t,m,arms=job
    return D/f'{g}-{t}-{m}.gz'

def load(job):
    b=json.loads(gzip.decompress(filename(job).read_bytes()))
    k,g,t,m,arms=job
    assert (g,t,m/10,arms)==(b['group'],b['tag'],b['limit'],list(b['arms']))
    return b

def generate():
    check()
    old=origin.read(OLD/'inputs.json')
    cases=old.copy()
    proto=old['N2_120_19_25']
    assert proto['counts']==[[84,36],[64,56]]
    known={tuple(n[0] for n in c['counts']) for c in old.values()
           if c['deadline_ms']==19 and len(c['counts'][0])==2}
    # All pairs with the missed composition on either side, including repetition.
    for a in range(36,85):
        for b in range(36,85):
            if 64 not in (a,b) or (a,b) in known:continue
            name=f'P_{a}_{b}'
            cases[name]=dict(proto,id=name,counts=[[a,120-a],[b,120-b]])
    jobs=[]
    def add(g,t,limit,arms):
        jobs.append([len(cases[t]['counts'][0]),g,t,limit,arms.split()])
    primary='Both NoFront Reserve Combined'
    for t in sorted(old):
        short=t.startswith(('F2_120_19_','N2_120_19_'))
        add('main',t,800,primary+(' Repair Guard' if short else ''))
        if t.startswith(('F2_160_35_','N2_160_35_')):
            for limit in [740,760]:add('stress',t,limit,primary)
    for t in sorted(set(cases)-set(old)):
        add('pair',t,800,'Both Repair Guard Combined')
    seen={(j[2],j[3]) for j in jobs}
    previous={(v['tag'],round(float(v['limit_C'])*10)) for v in read_csv(OLD/'tables/boundary.csv')}
    for t,m in sorted(previous-seen):add('edge',t,m,primary)
    assert len(old)==450 and len(previous)==6 and len(jobs)==len({(j[2],j[3])for j in jobs})
    rng=random.Random(251225948)
    rng.shuffle(jobs)
    for j in jobs:rng.shuffle(j[-1])
    origin.write(P/'cases.json',cases)
    origin.write(P/'jobs.json',jobs)
    print('unique inputs',len(cases),'jobs',len(jobs),'calls',sum(len(j[-1]) for j in jobs))

if __name__=='__main__':generate()

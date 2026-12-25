"""Archive every run and candidate, including rejected attempts and the GA traces."""
from pathlib import Path
import sys,json,lzma,time,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
import inputs as v
RAW=v.P/'raw'
core=[('Bridge',0),('Zhou',0),('Li',0)]+[('Yao',r)for r in range(5)]
supp=[('YaoSeed',0)]
ca=[('CAuWS',0)]
groups=sorted({v.d.series(t) for t in v.cases})
def parts():
    for group in groups:
        tags=sorted(t for t in v.cases if v.d.series(t)==group)
        assert len(tags)==50
        for i in (0,1):
            yield RAW/f'{group}_{i+1}.jsonl.xz',tags[i*25:i*25+25],core
        yield RAW/f'CAuWS_{group}.jsonl.xz',tags,ca
    for label in ('K2','K4','L8'):
        tags=sorted(t for t,c in v.cases.items()if label==('L8' if len(c['counts'])==8 else 'K'+str(len(c['counts'][0]))))
        yield RAW/f'YaoSeed_{label}.jsonl.xz',tags,supp

def records(path,tags,arms):
    with lzma.open(path,'rt',encoding='utf-8')as data:
        for t,row in zip(tags,data,strict=True):
            runs=json.loads(row)
            assert [(a['tag'],a['arm'],a['trial']) for a in runs]==[(t,n,r) for n,r in arms]
            yield t,runs

def bundle(t,arms):return [v.load(n,t,r) for n,r in arms]
def process(path,tags,arms):
    if not path.exists():
        temp=path.with_suffix('.tmp')
        with lzma.open(temp,'wt',encoding='utf-8',preset=4) as out:
            for t in tags:
                out.write(json.dumps(bundle(t,arms),separators=(',',':'),allow_nan=False)+'\n')
        temp.replace(path)
    for t,runs in records(path,tags,arms):
        assert runs==bundle(t,arms)
    print(path.name,path.stat().st_size,flush=True)

def pack():
    RAW.mkdir(exist_ok=True)
    pending={p:(tags,arms) for p,tags,arms in parts()}
    done=set()
    while pending:
        ready=[p for p,(ts,arms) in pending.items()if all(v.path(n,t,r).is_file()for t in ts for n,r in arms)]
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(pending))
            time.sleep(4)
            continue
        for path in ready:
            tags,arms=pending.pop(path)
            process(path,tags,arms)
            done.update(v.path(n,t,r) for t in tags for n,r in arms)
    assert len(done)==5500 and set(v.W.glob('*.gz'))==done
    print('PASS',len(done),flush=True)

if __name__=='__main__':pack()

"""One dimension and electrical profile per interpreter."""
import os,sys,gzip,json,subprocess,collections,concurrent.futures
from pathlib import Path
R=Path(__file__).resolve().parents[1]
ref=json.load(gzip.open(R/'refs/previous.json.gz'))
cases=json.loads((R.parent/'pilot/algorithm/cases.json').read_text());cases.update(json.loads((R/'extra.json').read_text()))
def one(group):
    f=R/'logs'/('direct-'+group[0]+'.log')
    with f.open('w') as log:
        k=subprocess.run([sys.executable,'-I','-S','-B',R/'src/standalone.py',*group],stdout=log,stderr=subprocess.STDOUT)
    print(k.returncode,len(group),group[0],flush=True)
    return k.returncode
cases.update(json.loads((R/'novel.json').read_text()))
cases.update(json.loads((R/"probes.json").read_text()))
if __name__=='__main__':
    n=int(sys.argv[1]); tags=sys.argv[2:] or (list(ref)+list(json.loads((R/"probes.json").read_text())))
    grouped=collections.defaultdict(list)
    (R/'logs').mkdir(exist_ok=True)
    for tag in tags:
        c=cases[tag];dim=len(c['counts'][0])
        grouped[dim,c.get('profile'),c['plant'].split('-')[-1],c['limit_C'] if dim==4 else None].append(tag)
    batches=[]
    for key,ts in grouped.items():
        cols=(len(ts)+13)//14
        if key[0]==4 and len(ts)>14:cols=4
        ts.sort(key=lambda t:-len(cases[t]['counts']))
        batches.extend(ts[i::cols] for i in range(cols))
    batches.sort(key=lambda g:-sum(len(cases[t]['counts']) for t in g))
    with concurrent.futures.ThreadPoolExecutor(n) as pool:sys.exit(int(any(list(pool.map(one,batches)))))

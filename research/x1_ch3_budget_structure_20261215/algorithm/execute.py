from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from search import *
def output(stage,tag):return ROOT/'evidence'/stage/(tag+'.json.gz')
def run(stage,tag,variants,fresh=False):
    o=Study(tag)
    for v in variants:
        r=o.solve(v,cold=fresh)
        if v['name']=='C0':o.compare()
        if stage=='budget' and v['name']=='C0' and r['meta'].get('stop')=='pool':
            variants.append(cfg('pool256',pool=256))
    payload=o.archive()
    if stage=='links':
        from ranks import diagnose
        payload['ranks']=diagnose(o)
    save(output(stage,tag),payload)
    print(stage,tag,[(k,r['meta'].get('checks'),len(r['seeds']),len(r['picks']),round(o.receipts[r['winner']]['J'],6) if r['winner'] else r['status']) for k,r in o.runs.items()],flush=True)
def budget():
    return [cfg('C0')]+[cfg('checks'+str(n),checks=n) for n in (768,1536)]+[cfg('seeds'+str(n),seeds=n) for n in (28,32,40)]+[cfg('picks'+str(n),picks=n) for n in (6,8)]
if __name__=='__main__':
    stage,tag=sys.argv[1:3]
    if stage=='budget':run(stage,tag,budget())
    else:run(stage,tag,json.loads(sys.argv[3]),stage.startswith('cold/'))

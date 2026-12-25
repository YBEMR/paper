from pathlib import Path
import sys,json,csv,statistics as stats,gzip,itertools,collections,hashlib
Q=Path(__file__).resolve().parent
ROOT=Q.parent; OUT=Q/'tables'
sys.path[:0]=[str(Q),str(ROOT/'joint'),str(ROOT/'f8'),str(ROOT/'study'),str(ROOT)]
from spec import cases,group,N,H,T,bench,rd,savecsv,rows
W=json.load(open(ROOT/'joint/fresh.json'))
dev={t:c for t,c in cases.items() if group(t) in ('prior100','base540')}
thermal={**T,**H}
prev={**dev,**W}
orig={r['tag']:r for f in ['cases.csv','fresh_cases.csv']for r in rows(ROOT/'joint/outputs'/f) if r['arm']=='R8x4'and r['tag']in prev}
focus=sorted(t for t in dev if orig[t]['status']=='no_solution')
assert len(focus)==27
def events(c):
    rows=[];sec=c['scene_s'];K=len(c['counts'][0])
    for s,counts in enumerate(c['counts']):
        for k,n in enumerate(counts):
            for i in range(n*sec):
                r=s*sec*10000+((K*i+k)*10000+K*n-1)//(K*n)
                rows.append((r,k))
    free=0
    for r,k in sorted(rows):
        free=max(free,r)+3
        yield r,k,r+c['deadline_ms']*10,free-3,free
def configset(ts):
    return sorted({(tuple(n),prev[t]['deadline_ms']) for t in ts for n in prev[t]['counts']})
def template(n,d):return '_'.join(map(str,(*n,d)))
def baseline(t):
    loc='confirm' if t in W else 'raw'
    return rd(ROOT/'joint'/loc/(t+'.gz'))['R8x4']

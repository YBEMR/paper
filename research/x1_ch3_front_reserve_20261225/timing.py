"""Include every timing. Use the per-input median of three as a robustness check."""
import sys
from pathlib import Path
from statistics import median
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b,confirm,repeat

def main():
    records={};expected={}
    for j in confirm.jobs():
        k,g,t,m,arms=j
        if m!=800 or t.startswith('P_'):continue
        r=b.load(j)['arms']
        for name in ['Both','Guard']:
            expected[t,name]=r[name]
            records[t,name,1]=r[name]['cpu']
    design={t:arms for k,t,arms in repeat.select()}
    for k in [2,4]:
        for r in b.read_csv(b.T/f'timing{k}.csv'):
            t=r['tag'];a=r['arm'];s=int(r['run'])
            u=expected[t,a]
            assert (u['winner'] or '')==r['winner'] and u['status']==r['status']
            assert int(r['paths'])==len(u['after']) and s in [2,3]
            order=design[t] if s==2 else design[t][::-1]
            assert order[int(r['position'])-1]==a
            assert (t,a,s) not in records
            records[t,a,s]=float(r['cpu_s'])
    assert len(records)==2700 and all(x>0 for x in records.values())
    tags=sorted(design)
    out=[]
    for label,scope in [('main450',tags),('double400',[t for t in tags if not t.startswith('L8')]),
                        ('L8',[t for t in tags if t.startswith('L8')]),('new300',[t for t in tags if t.startswith('N')])]:
        for trial in [1,2,3,'sum','median']:
            def elapsed(t,a):
                times=[records[t,a,m]for m in range(1,4)]
                if trial=='median':return median(times)
                if trial=='sum':return sum(times)
                return times[trial-1]
            ref=[elapsed(t,'Both')for t in scope]
            alt=[elapsed(t,'Guard')for t in scope]
            out.append(dict(group=label,round=trial,n=len(scope),Both_s=sum(ref),Guard_s=sum(alt),
                saved_pct=100*(1-sum(alt)/sum(ref)),faster=sum(x<y for x,y in zip(alt,ref)),
                worst_Guard_s=max(alt),worst_tag=scope[alt.index(max(alt))]))
    b.write('timing.csv',out)
if __name__=='__main__':main()

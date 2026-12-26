"""Post-hoc diagnostic of the four-class short-deadline group, without changing any result.
Check every reported Zhou/Li stop index from arrival times, frequency tables,
the independently integrated inlet at the second scene, and the archived policy.
For Yao-GE replay the earliest finish initializer and inspect every generation.
"""
from pathlib import Path
import sys,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import v,d,P,cases,number
from bundle import parts,read
from audit250 import auditor
from verify450 import base,rv,np
assert 'zl' not in sys.modules and 'yao' not in sys.modules
def spans(j):
    s=j[:,0]
    return dict(min_gap_ms=float(np.diff(s).min())/10,min_triple_span_ms=float((s[2:]-s[:-2]).min())/10)

def replay(tag,arm,rho=0,adjust=False):
    c,key,j,H,_,_,_,cl,ini=base.data(tag)
    K,_,beta,_,dur,act,bs=rv.physics(key)
    dur=dur.tolist()
    mode_dev=[0]*8+[1]*4
    free=[0,0];clock=list(map(int,cl));blocked=set();plan=[]
    x=act*np.array(dur)/10000
    zhou=np.exp(np.mean(np.log(x/np.exp(np.mean(np.log(x),axis=1))[:,None]),axis=0))
    R=np.repeat(np.diag(np.linalg.inv(K))[1:3],[8,4])
    T=ini
    for lo,hi in [(0,128),(128,256)]:
        if lo and arm=='Li':
            dt,code,_=rv.ledger(j[:lo],np.asarray(plan),H,cl,key)
            left=10000
            state=np.r_[ini,1.,0.]
            for h,q in zip(dt,code):
                n=min(left,int(h))
                state=rv.transition(key,int(q),n)[0]@state
                left-=n
                if not left:break
            assert left==0
            T=state[:8]
        if arm!='GE':
            free=[max(int(j[lo,0]),z)for z in free]
        boundary=free.copy();prev_freq=clock.copy()
        costs=x+beta*(bs-rv.px.ib)*np.array(dur)*np.repeat(T[1:3],[8,4])/10000
        scores=costs if rho==0 else (np.broadcast_to(zhou,x.shape)if arm=='Zhou' else R*costs)
        for i in range(lo,hi):
            _,k,due,_,ready=map(int,j[i])
            q=[]
            for f,dev in enumerate(mode_dev):
                end=max(ready,free[dev]+5*(clock[dev]!=f))+dur[k][f]
                while end in blocked or end+1 in blocked:end+=1
                if end+2<=due:q.append((end,f))
            if not q:return i,None
            soonest,f=min(q)
            end=soonest
            if arm!='GE':
                best=float('inf')
                for finish,a in q:
                    if finish>soonest+rho*(due-2-soonest)+1e-8:continue
                    score=scores[k,a]
                    if score<best-1e-12 or (abs(score-best)<=1e-12 and finish<end):
                        best=score;end=finish;f=a
            plan.append([f,end-dur[k][f],end])
            blocked.update((end,end+1));free[mode_dev[f]]=end;clock[mode_dev[f]]=f
        if adjust:
            for dev in [0,1]:
                ids=[i for i in range(lo,hi)if mode_dev[plan[i][0]]==dev]
                for a in reversed(range(len(ids))):
                    i=ids[a];freq,start,end=plan[i];k=int(j[i,1])
                    prev,_,when=plan[ids[a-1]]if a else (prev_freq[dev],0,boundary[dev])
                    nxt,until,_=plan[ids[a+1]]if a+1<len(ids)else (None,H,0)
                    def price(f):
                        return costs[k,f]+.000375*((prev!=f)+(nxt is not None and nxt!=f))
                    selected=freq
                    for other in range(8*dev,freq):
                        s=end-dur[k][other]
                        if s<max(int(j[i,4]),when+5*(prev!=other)):continue
                        if nxt is not None and end+5*(nxt!=other)>until:continue
                        if price(other)<price(selected)-1e-12:selected=other
                    plan[i][:2]=[selected,end-dur[k][selected]]
                if ids:clock[dev]=plan[ids[-1]][0]
    return -1,rv.digest(plan)

def check(tag,b):
    jobs=base.data(tag)[2]
    row=dict(tag=tag,**spans(jobs))
    for run in b['runs'][:5]:
        n=run['arm']
        if n not in ('Zhou','Li','GE'):continue
        rec=run['attempts']
        if n=='GE':
            miss,h=replay(tag,n)
            if rec:
                q,=rec
                assert q['inserted']==bool(h) and h==q['greedy_hash']
                row.update(greedy_first_miss=miss,GE_longest_prefix=max(x[0] for x in q['trace']),
                           GE_timed=sum(x[1]for x in q['trace']))
            else:row.update(greedy_first_miss='',GE_longest_prefix='',GE_timed='')
        else:
            stops=[]
            for trial in rec:
                miss,h=replay(tag,n,trial['rho'],trial['adjust'])
                assert miss==trial['index']and h==trial.get('id'),(tag,n,trial,miss,h)
                stops.append(miss)
            row.update({n+'_checks':len(stops),n+'_first_scene_failures':sum(0<=x<128 for x in stops),
                        n+'_stops':'|'.join(map(str,stops))})
    return dict(sorted(row.items()))
def run():
    rows=[]
    for p,tags in parts():
        if tags[0].startswith('C4_'):
            for t,b in read(p,tags):rows.append(check(t,b))
    assert len(rows)==50
    v.write('tight_replay.csv',sorted(rows,key=lambda x:x['tag']))
    others=[dict(tag=t,**spans(rv.calendar(c)[0])) for t,c in d.cases.items()if t.startswith('N4_120_19_')]
    assert len(others)==50
    v.write('old_tight_calendar.csv',sorted(others,key=lambda x:x['tag']))
    print('Independent four-class policy replays',sum(r['Li_checks']+r['Zhou_checks']for r in rows))
if __name__=='__main__':run()

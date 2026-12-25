"""Exploratory sweep of fixed candidate pools, after the planned runs.
For each plan independently certify the first passing 0.1 C grid point.
A schedule passing at T remains certified for any larger cap.
"""
import sys,os,json,gzip,math
from pathlib import Path
import multiprocessing as mp
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import audit as a
import summary as s
from audit import rv,np

def threshold(t):
    c=a.cases[t]
    g='rules' if t.startswith('F') else 'new'
    if t.startswith('F2_160'):g='heat'
    q=json.load(gzip.open(a.D/f'{g}-{t}-80.gz'))
    j,H=rv.calendar(c)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    pk,up,inlet,cl,ini=a.history(key,c['history_period'],c['entry_clock'],72.5)
    assert max(up,inlet)<=72.5
    ids=set()
    for arm in ('Both','ColdRank','ColdDP','Cold'):
        ids.update(s.pool(q['arms'].get(arm,{})))
    out=[]
    for h in sorted(ids):
        p=np.asarray(q['plans'][h])
        assert rv.digest(p)==h
        dt,codes,sw=rv.ledger(j,p,H,cl,key)
        J,lo,_,_,_=rv.integrate(key,dt,codes,ini,1000)
        assert abs(J-q['cert'][h]['J'])<1e-6
        start=max(725,math.ceil(10*lo))
        assert start==725 or (start-1)/10<lo
        upper=None
        if start<=800:
            _,pk2,upper,_,_=rv.integrate(key,dt,codes,ini,start/10)
            assert upper<=start/10
        out.append(dict(tag=t,plan=h,sampled_C=lo,first_certified_C=start/10 if start<=800 else None,
                        upper_C=upper,history_upper_C=up,J=J))
    return out

def report(rows):
    first={(r['tag'],r['plan']):float(r['first_certified_C'] or 1000)for r in rows}
    data=s.load()
    cases={}
    for (g,t,l),q in data.items():
        if l!=80 or (g=='rules' and t.startswith('F2_160')):continue
        z=q['cert'];arms=q['arms']
        pools={k:s.pool(arms[k]) for k in ['Both','Two','DP2','ColdRank','ColdDP','Cold'] if k in arms}
        b=arms['Both'];h=b['winner']
        pools['Fixed80']=[h] if h else []
        if 'DP2' not in pools:pools['DP2']=b.get('initial',[])+b.get('after',[])[:2]
        pools['Before']=b.get('initial',[])
        if 'Cold' in pools:
            cold=pools['Cold']
            pools['Gate']=[min(cold,key=lambda k:(z[k]['ref'],k))] if cold else []
            pools['SafeRef']=cold
        assert t not in cases
        cases[t]={}
        for v in range(725,801):
            C=v/10
            result={}
            for k,ids in pools.items():
                choices=[i for i in ids if first[t,i]<=C]
                w=min(choices,key=lambda i:(z[i]['ref' if k=='SafeRef' else 'J'],i),default=None)
                if v==800 and k in arms:assert w==arms[k]['winner']
                if g=='heat' and v in (740,760,780,800) and k in arms:
                    assert w==data[g,t,int(C)]['arms'][k]['winner']
                result[k]=w
            cases[t][C]=(result,z)
    assert len(cases)==450
    changes=[];stats=[]
    for tag in sorted({t.rsplit('_',1)[0]for t in cases}):
        tags=[t for t in cases if t.startswith(tag+'_')]
        assert len(tags)==50
        for arm in next(iter(cases[tags[0]].values()))[0]:
            if arm=='Both':continue
            lost=set();gain=set();changed=set();nloss=ngain=ndiff=0
            maxextra=0
            for t in tags:
                for C,(r,z) in cases[t].items():
                    b=r['Both'];k=r[arm]
                    if b==k:continue
                    delta=None
                    if not k:lost.add(t);nloss+=1
                    elif not b:gain.add(t);ngain+=1
                    else:
                        delta=100*(z[k]['J']/z[b]['J']-1)
                        if abs(delta)<=s.EPS:continue
                        changed.add(t);ndiff+=1
                        maxextra=max(maxextra,delta)
                    changes.append(dict(tag=t,cap_C=C,arm=arm,Both=b,winner=k,extra_pct=delta))
            stats.append(dict(series=tag,arm=arm,n=len(tags),grid=76,
                lost_tags=len(lost),gained_tags=len(gain),diff_J_tags=len(changed),
                lost_points=nloss,gained_points=ngain,diff_J_points=ndiff,max_extra_pct=maxextra))
    s.write('sensitivity.csv',stats)
    s.write('grid_changes.csv.xz',changes)
    print('grid',len(rows),'distinct plans,',len(changes),'decision changes')
    for r in stats:
        if r['lost_tags'] or r['gained_tags']:print(*r.values())

if __name__=='__main__':
    if len(sys.argv)>1:
        with mp.get_context('fork').Pool(int(sys.argv[1])) as pool:
            rows=[x for result in pool.map(threshold,sorted(a.cases)) for x in result]
        s.write('cert_grid.csv.xz',rows)
    report(s.read(s.T/'cert_grid.csv.xz'))

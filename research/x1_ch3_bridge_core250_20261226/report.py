"""Use the previous five-way summary definitions on fresh results; add paired intervals and timing stability."""
from pathlib import Path
import sys,statistics,math,collections,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import d,v,W,cases,kdim,groups,orders,number,methods,P
from bundle import parts,read
import report5 as r
import numpy as np
from analysis import avg,med,win,pct,quantile95
# The old report's inventory function expects historical labels; never call it.
# Reuse only the per-run extraction and generic summary functions.
r.orders=orders
r.groups=groups
r.cases=cases
v.cases.update(cases)
names=r.names
def inventory():
    runs={};params=[];mapping=[]
    for path,tags in parts():
        for t,b in read(path,tags):
            for i,a in enumerate(b['runs'],1):
                z=r.compact(a,i,b['cpu'])
                rep=a['repeat']
                z['main']=int(i<=5)
                if z['arm']=='Bridge':z['trial']=0
                z['repeat']=rep
                k=t,z['arm'],z['trial'],rep
                assert k not in runs
                runs[k]=z
                if z['arm']=='Bridge':
                    row=a['row']
                    mapping.append(dict(tag=t,repeat=rep,status=z['status'],initial=z['initial'],
                        checks=z['checks'],local_trials=row['local'],resume=z['resume'],
                        patch=len(row['patch']),join=int('join'in row),
                        join_operation=(row.get('join')or{}).get('chosen')or'',
                        switch_count=z['switches'],winner=z['winner']))
                if z['arm']=='CAuWS':
                    for q in a['attempts']:
                        stats=q['stats']
                        h=q.get('id')
                        cert=a['cert'].get(h,{})
                        params.append(dict(tag=t,repeat=rep,width=q['setting'][0],pace=q['setting'][1],
                            cause=q.get('why')or('ok'if cert.get('safe')else 'thermal'),
                            elapsed_s=q['elapsed'],milp=stats.get('milp_calls',0),
                            limits=stats.get('limits',0),incumbents=stats.get('incumbents',0),
                            reused=stats.get('model_reuse',0),plan=h or '',J=cert.get('J',''),
                            safe=int(bool(cert.get('safe'))),winner=int(bool(h)and h==z['winner'])))
    assert len(runs)==2750 and sum(z['main'] for z in runs.values())==1250
    assert len(params)==4*sum(z['status']!='proof'for z in runs.values()if z['arm']=='CAuWS')
    v.write('calls.csv.xz',[runs[k]for k in sorted(runs)])
    for entry in mapping:
        t=entry['tag']
        peers='|'.join(n for n in names[1:]if win(runs[t,n,0,0]))
        entry.update(main_successful_peers=peers or 'none',
            main_miss=int(entry['repeat']==0 and entry['status']!='ok' and bool(peers)))
    v.write('bridge.csv',sorted(mapping,key=lambda x:(x['tag'],x['repeat'])))
    v.write('parameters.csv',sorted(params,key=lambda x:(x['tag'],x['repeat'])))
    times=[];totals=[]
    for t in sorted(cases):
        if number(t)>10:continue
        for n in names:
            a=[runs[t,n,0,j] for j in range(3)]
            if n=='Yao-GE':assert len({x['seed'] for x in a})==1
            times.append(dict(tag=t,group=d.series(t),arm=n,
                consistent_success=int(len({win(x)for x in a})==1),
                consistent_plan=int(len({x['winner']for x in a})==1),
                cpu0_s=a[0]['cpu_s'],cpu1_s=a[1]['cpu_s'],cpu2_s=a[2]['cpu_s'],
                cpu_median_s=med([x['cpu_s']for x in a]),wall_median_s=med([x['wall_s']for x in a]),
                successes=sum(map(win,a)),limit_runs=sum(map(r.capped,a))))
    for g in ['all',*groups]:
        for n in names:
            a=[x for x in times if (g=='all' or x['group']==g)and x['arm']==n]
            totals.append(dict(group=g,arm=n,N=len(a),consistent_success=sum(x['consistent_success']for x in a),
                consistent_plan=sum(x['consistent_plan']for x in a),main_cpu_s=avg([x['cpu0_s']for x in a]),
                mean_of_medians_s=avg([x['cpu_median_s']for x in a]),median_of_medians_s=med([x['cpu_median_s']for x in a]),
                p95_of_medians_s=quantile95([x['cpu_median_s']for x in a])))
    v.write('repeats.csv',times)
    v.write('repeat_summary.csv',totals)
    return {(t,n,s):u for (t,n,s,p),u in runs.items()if p==0}

def intervals(D):
    # Draw whole base-pair IDs within K strata. Reuse a sampled index across all conditions.
    rng=np.random.Generator(np.random.PCG64(np.random.SeedSequence(20261226).spawn(5)[4]))
    weights={k:np.array([np.bincount(q,minlength=50)for q in rng.integers(0,50,size=(10000,50))],float)
             for k in (2,4)}
    result=[]
    for g,ts in r.slices():
        identical=[all(win(D[t,h,0])for h in names)for t in ts]
        # Cache the multiplicities as columns. Missing intersections stay missing.
        w=np.column_stack([weights[kdim(t)][:,number(t)-1]for t in ts])
        for n in names[1:]:
            b=[D[t,'Bridge',0]for t in ts]
            o=[D[t,n,0]for t in ts]
            pair=[win(x)and win(y)for x,y in zip(b,o)]
            savings=np.asarray([pct(x['J'],y['J'])if s else 0. for x,y,s in zip(b,o,pair)])
            records=[('success_delta_pp',np.array([100*(int(win(x))-int(win(y)))for x,y in zip(b,o)]),np.ones(len(ts))),
                     ('pair_saved_pct',savings,np.asarray(pair,float)),
                     ('five_saved_pct',savings,np.asarray(identical,float)),
                     ('cpu_delta_s',np.array([x['cpu_s']-y['cpu_s']for x,y in zip(b,o)]),np.ones(len(ts)))]
            for name,val,mask in records:
                size=int(mask.sum())
                den=w@mask
                good=den>0
                dist=(w@(val*mask))[good]/den[good]
                lo,hi=np.quantile(dist,[.025,.975])if len(dist)else ('','')
                result.append(dict(group=g,other=n,metric=name,N=size,
                    clusters=len({(kdim(t),number(t)) for t,m in zip(ts,mask)if m}),
                    estimate=val@mask/size if size else '',lo=lo,hi=hi,defined=len(dist),resamples=10000))
    v.write('intervals.csv',result)

def conditioned(D):
    rows=[]
    for g,ts in r.slices():
        ts=[t for t in ts if all(win(D[t,n,0])for n in names)]
        for n in names:
            ej=[D[t,n,0]['J'] for t in ts]
            per=[1000*e/(len(cases[t]['counts'])*sum(cases[t]['counts'][0]))for e,t in zip(ej,ts)]
            values=[pct(D[t,'Bridge',0]['J'],D[t,n,0]['J'])for t in ts]
            rows.append(dict(group=g,arm=n,n=len(ts),mean_J=avg(ej),mean_mJ_request=avg(per),
                mean_saved_pct=avg(values),cpu_s=avg([D[t,n,0]['cpu_s']for t in ts])))
    v.write('same_work.csv',rows)

if __name__=='__main__':
    D=inventory()
    C={a['tag']:a for a in v.csvread(v.T/'feasibility.csv')}
    assert set(C)==set(cases) and len(D)==2250
    r.by_input(D,C)
    r.reports(D,C)
    intervals(D)
    conditioned(D)

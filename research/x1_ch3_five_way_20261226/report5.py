"""Compute the single-call comparison, common subsets and seed diagnostics."""
import math,sys,collections,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol5 import P,v,d,F,L,orders,cases,methods,jobs,groups,key
from archive5 import parts,read
import analysis as old
from analysis import win,avg,med,rate,pct,flag,EPS
assert Path(old.__file__)==L/'analysis.py'
names=methods[:-1]+['Yao-GE']
def label(n):return 'Yao-GE' if n=='GE' else n
def structure(t):
    c=cases[t]
    return f"{len(c['counts'])}x{len(c['counts'][0])}"
def slices():
    ts=sorted(cases)
    yield 'all',ts
    for g in ('2x2','2x4','8x2'):
        yield g,[t for t in ts if structure(t)==g]
    for g in groups:
        yield g,[t for t in ts if d.series(t)==g]

def compact(a,position,cpu):
    n=label(a['arm'])
    b=dict(a,arm=n)
    if n=='Bridge':
        b.update({k:a['row'][k]for k in ('status','winner','cpu','wall','jobs','inlet')})
    z=old.simplify(a['tag'],b)
    z.pop('envelope')
    z.update(series=d.series(a['tag']),logical_cpu=cpu,position=position,jobs=b['jobs'],
             inlet_C=b['inlet'],main=int(a['trial']==0))
    if n=='Yao-GE' and a['attempts']:
        assert z['seed']==key(a['tag'],a['trial']) and z['evaluations']==10100
    return z

def inventory():
    previous={(a['tag'],a['arm'],0):a for a in v.csvread(L/'tables/calls.csv')
              if a['arm'] in ['Zhou','Li','CAuWS'] and a['tag'] in cases and a['trial']=='0'}
    previous.update({(a['tag'],label(a['arm']),int(a['trial'])):a
        for a in v.csvread(F/'tables/calls.csv.xz') if a['arm']=='GE' or (a['arm']=='Bridge'and a['trial']=='0')})
    assert len(previous)==4050
    calls={}
    params=[]
    regression=[]
    for path,tags in parts():
        for t,b in read(path,tags):
            for i,a in enumerate(b['runs'],1):
                z=compact(a,i,b['cpu'])
                n,r=z['arm'],z['trial']
                k=t,n,r
                assert k not in calls
                calls[k]=z
                if n=='CAuWS':
                    for q in a['attempts']:
                        stats=q['stats']
                        h=q.get('id')
                        cert=a['cert'].get(h,{})
                        params.append(dict(tag=t,width=q['setting'][0],pace=q['setting'][1],
                            cause=q.get('why')or('ok'if cert.get('safe')else 'thermal'),
                            elapsed_s=q['elapsed'],milp=stats.get('milp_calls',0),
                            limits=stats.get('limits',0),incumbents=stats.get('incumbents',0),
                            reused=stats.get('model_reuse',0),plan=h or '',J=cert.get('J',''),
                            safe=int(bool(cert.get('safe'))),winner=int(bool(h)and h==z['winner'])))
                p=previous[k]
                same_status=p['status']==z['status']
                same_plan=p['winner']==z['winner']
                if n!='CAuWS':assert same_status and same_plan,k
                if same_plan and win(z):assert abs(float(p['J'])-z['J'])<1e-6
                regression.append(dict(tag=t,arm=n,trial=r,old_status=p['status'],new_status=z['status'],
                    same_status=int(same_status),same_success=int(bool(p['winner'])==win(z)),
                    same_plan=int(same_plan),old_plan=p['winner'],new_plan=z['winner'],
                    old_J=p['J'],new_J=z['J'],old_milp_limits=p.get('milp_limits',''),
                    old_setting_limits=p.get('setting_limits',''),new_milp_limits=z['milp_limits'],
                    new_setting_limits=z['setting_limits']))
    assert set(calls)==set(previous)
    assert len(params)==4*sum(calls[t,'CAuWS',0]['status']!='proof' for t in cases)
    v.write('calls.csv.xz',[calls[k]for k in sorted(calls)])
    regression.sort(key=lambda x:(x['tag'],x['arm'],x['trial']))
    v.write('regression.csv.xz',regression)
    v.write('parameters.csv',sorted(params,key=lambda x:x['tag']))
    for n in names:
        rows=[z for z in regression if z['arm']==n]
        print(n,len(rows),'status/solved/plan',*(sum(x[k]for x in rows)
              for k in ('same_status','same_success','same_plan')))
    return calls

def by_input(D,C):
    pairs=[]
    for t in sorted(cases):
        c=cases[t]
        b=D[t,'Bridge',0]
        row=dict(tag=t,series=d.series(t),scenes=len(c['counts']),classes=len(c['counts'][0]),
            rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],requests=C[t]['requests'],
            classification=C[t]['classification'],all_five=int(all(win(D[t,n,0])for n in names)),
            order='|'.join(map(label,orders[t])))
        for n in names:
            a=D[t,n,0]
            assert a['jobs']==C[t]['jobs']
            row.update({n:a['status'],n+'_J':a['J'],n+'_cpu_s':a['cpu_s'],
                        n+'_wall_s':a['wall_s'],n+'_upper_C':a['upper_C']})
            if n!='Bridge':
                row[n+'_saved_pct'],row[n+'_outcome']=old.pair(b,a)
        ca=D[t,'CAuWS',0]
        ge=[D[t,'Yao-GE',r]for r in range(5)]
        row.update(milp_limits=ca['milp_limits'],setting_limits=ca['setting_limits'],
            GE_successes_of_5=sum(map(win,ge)),GE_mean_J=avg([a['J']for a in ge if win(a)]),
            GE_mean_cpu_s=avg([a['cpu_s']for a in ge]))
        pairs.append(row)
    v.write('paired.csv',pairs)

def summarize(g,n,ts,D,C):
    q=old.metrics(g,n,ts,D,C)
    timing=old.clock(g,n,ts,D,'scope')
    q.update(Bridge_mean_J=q['Bridge_sum_J']/q['common']if q['common']else '',
             other_mean_J=q['other_sum_J']/q['common']if q['common']else '')
    q.update({k:timing[k]for k in ['cpu_mean_s','cpu_median_s','cpu_p95_s','wall_mean_s',
                                    'Bridge_cpu_saved_pct','Bridge_faster']})
    return q

def capped(a):return bool(a['milp_limits']or a['setting_limits'])

def reports(D,C):
    metrics=[];timing=[];intersection=[];sensitivity=[];patterns=[];seeds=[];work=[]
    for g,ts in slices():
        same=[t for t in ts if all(win(D[t,n,0])for n in names)]
        feasible=[t for t in ts if C[t]['classification']=='feasible']
        for n in names:
            rows=[D[t,n,0]for t in ts]
            metrics.append(summarize(g,n,ts,D,C))
            # Share of the identical success set where this method has the
            # smallest energy, counting ties separately at the same tolerance.
            gaps=[pct(D[t,n,0]['J'],min(D[t,h,0]['J'] for h in names if h!=n)) for t in same]
            intersection.append(dict(**summarize(g,n,same,D,C),
                                      sole_lowest=sum(x>EPS for x in gaps),
                                      joint_lowest=sum(abs(x)<=EPS for x in gaps)))
            common=[t for t in ts if win(D[t,n,0]) and win(D[t,'Bridge',0])]
            for scope,subset in [('all',ts),('feasible',feasible),('common',common),('all_five',same),
                                 ('success',[t for t in ts if win(D[t,n,0])]),
                                 ('failure',[t for t in ts if not win(D[t,n,0])])]:
                timing.append(old.clock(g,n,subset,D,scope))
            totals={k:sum(z[k]for z in rows if z[k]!='')for k in
               ['checks','kept_plans','attempts','rejected','milp_calls','milp_limits','incumbents',
                'setting_limits','block_hits','thermal_resolves','evaluations','unique_timed']}
            work.append(dict(group=g,arm=n,inputs=len(ts),inputs_with_limits=sum(map(capped,rows)),**totals))
        for yes in (False,True):
            sample=[t for t in ts if capped(D[t,'CAuWS',0])==yes]
            sensitivity.append(dict(capped=int(yes),**summarize(g,'CAuWS',sample,D,C)))
        counts=collections.Counter((C[t]['classification'],tuple(n for n in names if win(D[t,n,0])))for t in ts)
        for (status,comb),count in sorted(counts.items()):
            patterns.append(dict(group=g,classification=status,solvers='|'.join(comb)or'none',inputs=count))
        for r in range(5):
            V={(t,n,0):D[t,n,(r if n=='Yao-GE' else 0)]for t in ts for n in names}
            common=[t for t in ts if all(win(V[t,n,0]) for n in names)]
            share=summarize(g,'Yao-GE',common,V,C)
            seeds.append(dict(trial=r,changed_solved_vs_seed0=sum(win(V[t,'Yao-GE',0])!=
              win(D[t,'Yao-GE',0])for t in ts),all_five=len(common),shared_saved_pct=share['mean_saved_pct'],
              **summarize(g,'Yao-GE',ts,V,C)))
    for name,records in [('comparison',metrics),('timing',timing),('intersection',intersection),
                         ('cauws_sensitivity',sensitivity),('coverage',patterns),('seeds',seeds),('work',work)]:
        v.write(name+'.csv',records)
    for a in metrics[:5]:
        print(a['arm'],a['solved'],a['mean_saved_pct'],a['cpu_mean_s'])
    print('shared',intersection[0]['N'])

if __name__=='__main__':
    D=inventory()
    C={a['tag']:a for a in v.csvread(v.T/'feasibility.csv')}
    assert set(C)==set(cases)
    by_input(D,C)
    reports(D,C)

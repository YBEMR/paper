"""Unconditional coverage and runtime, and matched energy for each case and seed."""
from pathlib import Path
from collections import Counter,defaultdict
from statistics import mean,median
import sys,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import P,L,v,d,arms,seeds,cases,key,kdim,loc,groups
from pack450 import read,parts

EPS=1.e-6
GA=arms[:4]
def avg(x):return mean(x)if x else ''
def mid(x):return median(x)if x else ''
def p95(x):return sorted(x)[math.ceil(.95*len(x))-1]if x else ''
def pct(x,y):return 100*x/y if y else ''
def saving(x,y):return 100*(1-x/y) if y else ''
def take(t,r,n,b):
    run=b.get('row',b)
    winner=run['winner']
    z=b['cert'].get(winner,{})
    q=(b.get('attempts')or[{}])[0]
    gd=q.get('greedy_cert')or{}
    trace=q.get('trace',[])
    valid=[g for g,step in enumerate(trace)if step[2]]
    if valid:assert trace[valid[0]][3]>0
    seen=1/q['seen_fitness']if valid else ''
    lane,pos,order=loc[t,r]
    return dict(tag=t,series=d.series(t),trial=r,arm=n,seed=key(t,r)if n!='Bridge'else'',
        lane=lane,position=pos,order=order.index(n),status=run['status'],winner=winner or '',
        J=z.get('J',''),peak_C=z.get('peak',''),upper_C=z.get('upper',''),cpu_s=run['cpu'],wall_s=run['wall'],
        inserted=int(q.get('inserted',False)),greedy_J=gd['J']if gd.get('safe')else'',
        copies=q.get('elite_copies',''),evaluations=len(trace)*100,
        initial_safe=trace[0][2]if trace else '',safe_gen_count=len(valid),
        first_gen=min(valid,default=''),last_gen=max(valid,default=''),best_gen=q.get('seen_generation'),
        first_J=1/trace[valid[0]][3]if valid else '',seen_J=seen,
        lost=int(bool(valid)and not winner),timed=sum(step[1]for step in trace),
        positive=sum(step[2]for step in trace),last_safe=trace[-1][2]if trace else '',
        unique_timed=q.get('unique_timed',''),max_prefix=max((step[0]for step in trace),default=''))

def collect():
    prior={(s['tag'],int(s['trial']),s['arm']):s for s in v.csvread(L/'tables/calls.csv')
           if s['tag']in cases and s['arm']in ('Bridge','Yao','YaoSeed')}
    D={};reg=[]
    for p,jobs in parts():
        for t,r,batch in read(p,jobs):
            for n in arms:
                z=D[t,r,n]=take(t,r,n,batch[n])
                prev={'R':'Yao','Bridge':'Bridge','GE':'YaoSeed'}.get(n)
                if not prev or (n!='R' and r!=0):continue
                x=prior[t,r,prev]
                if n!='Bridge':assert not x['seed'] or int(x['seed'])==z['seed']
                if n=='R':
                    assert int(x['timed'])==z['timed'] and int(x['safe'])==z['positive']
                reg.append(dict(tag=t,trial=r,arm=n,prior=prev,same_status=int(x['status']==z['status']),
                    same_choice=int(x['winner']==z['winner']),old_J=x['J'],new_J=z['J'],
                    delta_J=(z['J']-float(x['J']))if z['J'] and x['J']else''))
    assert len(D)==11250 and len(reg)==3150
    assert len({z['seed'] for z in D.values()if z['arm']=='R'})==2250
    v.write('calls.csv.xz',[D[k]for k in sorted(D)])
    v.write('regression.csv',sorted(reg,key=lambda z:(z['tag'],z['trial'],z['arm'])))
    print('prior',Counter((z['arm'],z['same_status'],z['same_choice']) for z in reg))
    return D

def strata():
    ts=sorted(cases)
    yield 'all',ts,seeds
    for r in seeds:yield 'trial'+str(r),ts,[r]
    yield 'two_scenes_two_classes',[t for t in ts if not t.startswith('L') and kdim(t)==2],seeds
    yield 'two_scenes_four_classes',[t for t in ts if kdim(t)==4],seeds
    yield 'eight_scenes',[t for t in ts if t.startswith('L')],seeds
    for g in groups:yield g,[t for t in ts if d.series(t)==g],seeds

def summarize(name,ts,rs,n,D,feas):
    rows=[D[t,r,n]for t in ts for r in rs]
    count=[sum(bool(D[t,r,n]['winner']) for t in ts)for r in rs]
    casesolved=[sum(bool(D[t,r,n]['winner'])for r in rs)for t in ts]
    good=[z for z in rows if z['winner']]
    assert len(good)==sum(count)==sum(casesolved)
    f=sum(feas[t]for t in ts)
    u=[z['cpu_s']for z in rows]
    wall=[z['wall_s']for z in rows]
    history=[z for z in rows if z['seen_J']]
    began=[z for z in rows if z['initial_safe']]
    q=dict(group=name,arm=n,inputs=len(ts),trials=len(rs),calls=len(rows),solved=len(good),
        mean_per_trial=mean(count),min_per_trial=min(count),max_per_trial=max(count),
        rate_pct=pct(len(good),len(rows)),feasible_inputs=f,coverage_pct=pct(len(good),f*len(rs)),
        at_least_once=sum(x>0 for x in casesolved),every_trial=sum(x==len(rs) for x in casesolved),
        proof=sum(z['status']=='proof' for z in rows),max_upper_C=max((z['upper_C']for z in good),default=''),
        cpu_mean_s=mean(u),cpu_median_s=median(u),cpu_p95_s=p95(u),cpu_max_s=max(u),
        wall_mean_s=mean(wall),wall_median_s=median(wall),wall_max_s=max(wall),
        cpu_solved_mean_s=avg([z['cpu_s']for z in good]),cpu_fail_mean_s=avg([z['cpu_s']for z in rows if not z['winner']]))
    if n=='Bridge':return q,None
    losses=[z for z in history if not z['winner']]
    gap=[saving(z['J'],z['seen_J'])for z in good]
    search=dict(group=name,arm=n,calls=len(rows),searched=sum(bool(z['evaluations']) for z in rows),
        evaluated=sum(z['evaluations'] for z in rows),timed=sum(z['timed'] for z in rows),
        safe_individuals=sum(z['positive']for z in rows),initial_safe=len(began),
        greedy_safe=sum(bool(z['greedy_J'])for z in rows),ever_safe=len(history),final_safe=len(good),
        first_after_gen0=len(history)-len(began),lost=len(losses),lost_pct=pct(len(losses),len(history)),
        lost_at_gen1=sum(z['last_gen']==0 for z in losses),
        lost_by_gen5=sum(z['last_gen']<5 for z in losses),
        lost_median_last_generation=mid([z['last_gen']for z in losses]),
        last_generation_worse=sum(s< -EPS for s in gap),mean_last_penalty_pct=-mean(gap)if gap else '',
        passive_best_rate_pct=pct(len(history),len(rows)),
        elite_copies=sum(z['copies']or 0 for z in rows),
        runs_using_elite=sum(bool(z['copies'])for z in rows),
        cases_ever_safe=len({z['tag'] for z in history}),cases_final_safe=len({z['tag'] for z in good}))
    return q,search

def compare(name,ts,rs,A,B,D):
    # Positive energy and time savings mean A is cheaper than B.
    pairs=[(D[t,r,A],D[t,r,B])for t in ts for r in rs]
    shared=[(a,b)for a,b in pairs if a['winner']and b['winner']]
    added=sum(bool(a['winner'])and not b['winner'] for a,b in pairs)
    lost=sum(bool(b['winner'])and not a['winner'] for a,b in pairs)
    return dict(group=name,method=A,reference=B,calls=len(pairs),added=added,lost=lost,
        rate_diff_pp=100*(added-lost)/len(pairs),neither=len(pairs)-len(shared)-added-lost,
        cpu_diff_s=mean(a['cpu_s']-b['cpu_s']for a,b in pairs),
        cpu_saved_pct=saving(math.fsum(a['cpu_s'] for a,b in pairs),math.fsum(b['cpu_s'] for a,b in pairs)),
        common_cpu_A=avg([a['cpu_s']for a,b in shared]),common_cpu_B=avg([b['cpu_s']for a,b in shared]),
        common_cpu_saved_pct=saving(math.fsum(a['cpu_s']for a,b in shared),math.fsum(b['cpu_s']for a,b in shared)),
        **energy([(a['tag'],a['J'],b['J'])for a,b in shared]))

def energy(items):
    groups=defaultdict(list)
    for t,x,y in items:groups[t].append(saving(x,y))
    vals=[s for gg in groups.values()for s in gg]
    sA=math.fsum(x for t,x,y in items)
    sB=math.fsum(y for t,x,y in items)
    return dict(pairs=len(items),inputs=len(groups),mean_saved_pct=avg(vals),
        input_equal_mean_pct=avg([mean(g)for g in groups.values()]),median_saved_pct=mid(vals),
        pooled_saved_pct=saving(sA,sB),sum_A_J=sA if items else '',sum_B_J=sB if items else '',
        lower=sum(x>EPS for x in vals),tie=sum(abs(x)<=EPS for x in vals),higher=sum(x< -EPS for x in vals),
        min_saved_pct=min(vals,default=''),max_saved_pct=max(vals,default=''))

def controls(name,ts,rs,D):
    options={'greedy':('G','greedy_J'),'G_best':('G','seen_J'),'R_best':('R','seen_J'),
             'Bridge':('Bridge','J'),'G':('G','J'),'GE':('GE','J'),'E':('E','J')}
    for a,b in [('GE','greedy'),('G_best','greedy'),('G','greedy'),('GE','G_best'),
                ('Bridge','greedy'),('Bridge','G_best'),('Bridge','R_best'),('E','R_best')]:
        i,x=options[a];j,y=options[b]
        vals=[(t,D[t,r,i][x],D[t,r,j][y]) for t in ts for r in rs]
        yield dict(group=name,method=a,reference=b,calls=len(vals),
            solved_A=sum(bool(u) for t,u,w in vals),solved_B=sum(bool(w)for t,u,w in vals),
            **energy([(t,u,w) for t,u,w in vals if u and w]))

def main():
    D=collect()
    feas={z['tag']:z['classification']=='feasible' for z in v.csvread(v.T/'feasibility.csv')}
    assert sum(feas.values())==348 and len(feas)==450
    paired=[];per=[];aggregate=[];reasons=[];diff=[];extra=[];inter=[];transitions=[]
    for t in sorted(cases):
        base=dict(tag=t,series=d.series(t),scenes=len(cases[t]['counts']),classes=kdim(t),
            deadline_ms=cases[t]['deadline_ms'],rate=sum(cases[t]['counts'][0]),feasible=int(feas[t]))
        row=dict(base)
        for n in arms:
            zs=[D[t,r,n]for r in seeds]
            assert feas[t] or not any(z['winner']for z in zs)
            row[n+'_successes']=sum(bool(z['winner'])for z in zs)
            row[n+'_J']=avg([z['J']for z in zs if z['winner']])
            row[n+'_cpu_s']=mean(z['cpu_s']for z in zs)
            if n!='Bridge':
                row[n+'_ever']=sum(bool(z['seen_J'])for z in zs)
                row[n+'_Bridge_saved_pct']=avg([saving(D[t,r,'Bridge']['J'],z['J'])for r,z in enumerate(zs) if z['winner']])
        per.append(row)
        for r in seeds:
            a=dict(base,trial=r,seed=key(t,r),order='-'.join(loc[t,r][2]),greedy_J=D[t,r,'G']['greedy_J'])
            for n in arms:
                z=D[t,r,n]
                a[n]=z['status']
                a[n+'_J']=z['J']
                a[n+'_cpu_s']=z['cpu_s']
                if n!='Bridge':
                    a[n+'_seen_J']=z['seen_J']
                    a[n+'_last_gen']=z['last_gen']
            paired.append(a)
    for group,ts,rs in strata():
        for n in arms:
            a,b=summarize(group,ts,rs,n,D,feas)
            aggregate.append(a)
            if b:reasons.append(b)
        contrasts=[('G','R'),('GE','E'),('E','R'),('GE','G'),('GE','R')]+[('Bridge',n)for n in GA]
        for a,b in contrasts:diff.append(compare(group,ts,rs,a,b,D))
        extra.extend(controls(group,ts,rs,D))
        patterns=Counter(tuple(int(bool(D[t,r,n]['winner']))for n in arms)for t in ts for r in rs)
        for p,c in sorted(patterns.items()):transitions.append(dict(group=group,**dict(zip(arms,p)),count=c))
        def effect(metric):
            vals={n:mean(metric(D[t,r,n])for t in ts for r in rs) for n in GA}
            R,E,G,GE=[vals[n]for n in GA]
            return dict(greedy_off_elite=G-R,greedy_on_elite=GE-E,elite_off_greedy=E-R,
                elite_on_greedy=GE-G,avg_greedy=(G-R+GE-E)/2,avg_elite=(E-R+GE-G)/2,
                interaction=GE-G-E+R)
        for label,metric in [('success_pp',lambda z:100*int(bool(z['winner']))),
                ('ever_pp',lambda z:100*int(bool(z['seen_J']))),('cpu_s',lambda z:z['cpu_s'])]:
            inter.append(dict(group=group,metric=label,**effect(metric)))
    for k,rows in [('by_input',per),('paired',paired),('summary',aggregate),('search',reasons),('matched',diff),
                   ('controls',extra),('factor_effects',inter),('patterns',transitions)]:v.write(k+'.csv',rows)
    for z in aggregate[:5]:print(z['arm'],z['solved'],z['rate_pct'],z['cpu_mean_s'])
    print('PASS',len(paired),len(per))

if __name__=='__main__':main()

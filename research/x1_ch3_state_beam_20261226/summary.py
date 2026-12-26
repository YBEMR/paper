"""Summaries from verified calls, without importing scheduling code."""
import os,sys,lzma,math,csv,collections,statistics as st
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import cases,tab,read,write,arms,widths,digest,group,family
def load():
    with lzma.open(tab/'calls.csv.xz','rt') as f:
        return {(r['tag'],r['arm']):r for r in csv.DictReader(f)}
res=load()
assert len(res)==len(arms)*len(cases)
meta={v['tag']:v for v in read(tab/'inputs.csv')}
tags=[t for t in cases if t==meta[t]['unique_tag']]
assert len(tags)==946
groups={'unique':tags,'historical':[t for t in tags if family(t)!='fresh']}
for g in ('standard','stress','order','hot','fresh'):
    groups[g]=[t for t in cases if family(t)==g]
groups['allOrdering']=[t for t in cases if family(t)=='order'or group(t)=='n2']
groups['cross550']=groups['standard']+groups['stress']
for g in sorted(set(map(group,cases))):
    groups[g]=[t for t in cases if group(t)==g]
def row(t,a):return res[t,a]
def safe(t,a):return row(t,a)['status']=='ok'
def metric(t,a,k='J'):
    z=row(t,a)[k]
    return float(z)if z else None
def mean(x):
    x=list(x)
    return st.fmean(x) if x else ''
def median(x):
    x=list(x)
    return st.median(x) if x else ''
def gain(t,a,b,k='J'):return (1-metric(t,a,k)/metric(t,b,k))*100
def cap(x):return math.ceil(.95*x)-1
def opts(x):return set(x['seeds'].split())
def pair(g,ts,a,b):
    both=[t for t in ts if safe(t,a) and safe(t,b)]
    ua=[t for t in ts if safe(t,a) and not safe(t,b)]
    ub=[t for t in ts if not safe(t,a) and safe(t,b)]
    eq=[t for t in both if metric(t,a,'first_J') and metric(t,b,'first_J')]
    gg=[gain(t,a,b)for t in both]
    return dict(scope=g,method=a,relative_to=b,n=len(ts),both=len(both),only_method=len(ua),only_ref=len(ub),
      method_J=mean(metric(t,a) for t in both),ref_J=mean(metric(t,b) for t in both),gain_pct=mean(gg),
      median_pct=median(gg),win=sum(z>1e-6 for z in gg),loss=sum(z<-1e-6 for z in gg),
      same_winner=sum(row(t,a)['winner']==row(t,b)['winner']for t in both),
      changed_mapping=sum(row(t,a)['mapping']!=row(t,b)['mapping']for t in both),
      changed_top=sum(row(t,a)['first_seed']!=row(t,b)['first_seed']for t in ts),
      changed_set=sum(opts(row(t,a))!=opts(row(t,b)) for t in ts),
      both_first=len(eq),first_gain_pct=mean(gain(t,a,b,'first_J')for t in eq),
      mean_cpu_delta_ms=mean(metric(t,a,'cpu_ms')-metric(t,b,'cpu_ms')for t in ts))
def general(g,ts,a,common):
    rows=[row(t,a)for t in ts];good=[r for r in rows if r['status']=='ok']
    c=collections.Counter(r['status'] for r in rows);times=sorted(float(r['cpu_ms'])for r in rows)
    one=[t for t in ts if metric(t,a,'first_J')]
    assert set(c)<={'proof','empty','ok','timing','temperature'} and all(safe(t,a) for t in one)
    return dict(scope=g,method=a,n=len(ts),solved=len(good),rate_pct=len(good)*100/len(ts),common=len(common),
          common_J=mean(metric(t,a)for t in common),common_vs_seq_pct=mean(gain(t,a,'Sequential') for t in common),
          common_vs_unified_pct=mean(gain(t,a,'Unified') for t in common),
          cpu_ms=mean(times),cpu_median_ms=median(times),cpu_p95_ms=times[cap(len(ts))],
          wall_ms=mean(float(r['wall_ms'])for r in rows),screen_ms=mean(float(r['screen_ms']or 0)for r in rows) if a not in ['Sequential','Unified']else '',
          proof=c['proof'],empty=c['empty'],timing=c['timing'],temperature=c['temperature'],
          scored=mean(int(r['scored']or 0) for r in rows) if a.startswith(('Fixed','State'))else '',
          tests=mean(int(r['partial'])+int(r['checks'])for r in rows),max_tests=max(int(r['partial'])+int(r['checks'])for r in rows),
          capped=sum(int(r['capped']) for r in rows),avg_paths=mean(int(r['paths'])for r in rows),
          first_only=len(one),extra_solved=len(good)-len(one),
          extra_saving_pct=mean(100*(1-metric(t,a)/metric(t,a,'first_J'))for t in one))
methods=['Independent','Sequential','Unified']+['State'+str(w) for w in widths]
comparisons=[(a,b) for a in methods for b in methods[:3] if a!=b]
comparisons+=[('State'+str(w),'Fixed'+str(w))for w in widths]
comparisons+=[('State'+str(w),'State'+str(v)) for w,v in zip(widths[1:],widths)]
comparisons+=[('State'+str(w),'State4') for w in (1,2,16)]
totals=[];pairs=[];full=[]
for g,ts in groups.items():
    common=[t for t in ts if all(safe(t,a) for a in arms)]
    for a in arms:totals.append(general(g,ts,a,common))
    for a,b in comparisons:pairs.append(pair(g,ts,a,b))
    for subset,roster in [('all13',arms),('joint5',methods[3:]),('strong7',methods[1:])]:
        sub=[t for t in ts if all(safe(t,a) for a in roster)]
        for a in roster:
            full.append(dict(scope=g,subset=subset,method=a,n=len(sub),mean_J=mean(metric(t,a)for t in sub),
              saved_vs_first_pct=mean(gain(t,a,roster[0])for t in sub),
              saved_vs_state4_pct=mean(gain(t,a,'State4') for t in sub)))
write(tab/'overview.csv',totals)
write(tab/'paired.csv',pairs)
write(tab/'common.csv',full)
details=[];changes=[];short=[];changed=[];savings=[]
for t in tags:
    base=dict(tag=t,family=family(t))
    details.append(dict(**base,**{a:row(t,a)['J'] or row(t,a)['status'] for a in arms}))
    for a in arms:
        r=row(t,a)
        short.append(dict(**base,method=a,**{col:r[col]for col in ['status','J','cpu_ms','wall_ms','screen_ms','peak_C','upper_C','first_J','before_DP_J','paths','checks','partial','retry','capped','unsafe']}))
    for a,b in [('Sequential','Independent'),('State4','Unified'),('State4','Sequential'),('State2','State4'),('State16','State4'),('State1','Sequential')]:
        if safe(t,a)!=safe(t,b):
            changes.append(dict(**base,method=a,relative_to=b,method_status=row(t,a)['status'],ref_status=row(t,b)['status'],
                    method_retry=row(t,a)['retry'],ref_retry=row(t,b)['retry']))
    for w in widths:
        a,b='State'+str(w),'Fixed'+str(w)
        x,y=row(t,a),row(t,b)
        if x['winner']!=y['winner'] or x['seeds']!=y['seeds']:
            changed.append(dict(**base,width=w,state=x['status'],fixed=y['status'],
                changed_first=int(x['first_seed']!=y['first_seed']),changed_set=int(opts(x)!=opts(y)),
                changed_winner=int(x['winner']!=y['winner']),state_J=x['J'],fixed_J=y['J'],
                pct=gain(t,a,b) if safe(t,a) and safe(t,b) else ''))
    if all(safe(t,a)for a in arms):
        savings.append(dict(**base,**{a:gain(t,a,'Sequential') for a in arms}))
write(tab/'outcomes.csv',details)
write(tab/'metrics.csv',short)
write(tab/'changed.csv',changes)
write(tab/'temperature.csv',changed)
write(tab/'common_savings.csv',savings)
for v in totals:
    if v['scope']=='unique':print(v['method'],v['solved'],round(v['common_J'],5),round(v['cpu_ms'],1))
print('PASS',len(short),len(full),len(savings),len(changed))
# Matched old/new conditions, keeping the same base numbers for each comparison.
transitions=[]
for left,right in [('n2','order128BA'),('order160AB','order160BA'),('swing','block'),
                   ('n8','hot128'),('dense','hot144'),('order160AB','hot160')]:
    for a in arms:
        c=collections.Counter()
        for i in range(1,51):
            x,y=[f'{g}_{i:02d}'for g in (left,right)]
            if right.startswith('hot'):assert cases[x]['counts']==cases[y]['counts']
            else:assert sorted(cases[x]['counts'])==sorted(cases[y]['counts'])
            c[safe(x,a),safe(y,a)]+=1
        transitions.append(dict(method=a,start=left,end=right,both=c[True,True],only_start=c[True,False],
                            only_end=c[False,True],neither=c[False,False]))
write(tab/'order_heat.csv',transitions)
# For a fair single-DP comparison, all statuses refer to seed 1 and its retuned plan only.
firsts=[]
for g in ['unique','standard','stress','hot','fresh','newHot','newTight']:
    ts=groups[g]
    same=[t for t in ts if all(metric(t,a,'first_J') for a in arms)]
    for a in arms:
        firsts.append(dict(scope=g,method=a,n=len(ts),first_solved=sum(bool(metric(t,a,'first_J'))for t in ts),
            common=len(same),first_J=mean(metric(t,a,'first_J')for t in same),
            first_saved_vs_seq_pct=mean(gain(t,a,'Sequential','first_J')for t in same),
            full_saved_vs_seq_pct=mean(gain(t,a,'Sequential')for t in same),
            same_top_as_seq=sum(row(t,a)['first_seed']==row(t,'Sequential')['first_seed']for t in same)))
write(tab/'one_seed.csv',firsts)
# Cases in which a wider or narrower beam uniquely helped.
odd=[]
for t in tags:
    flags=[int(safe(t,a))for a in methods[3:]]
    if len(set(flags))>1:
        odd.append(dict(tag=t,family=family(t),**{a:row(t,a)['status'] for a in methods}))
if odd:write(tab/'width_changes.csv',odd)

"""Paired comparisons. All means over a shared, explicitly tabulated denominator."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design import *
T=out
from statistics import fmean,median
L=['Zhou','Li','CAuWS','Yao-GE'];five=['Hybrid']+L;ab=['Exact','Hybrid']
data={(r['tag'],r['arm']):r for r in read(T/'calls.csv')}
past={r['tag']:r for r in read(Z/'tables/inputs.csv') if r['tag']in main}
jobs={r['tag']:int(r['requests'])for r in read(T/'inputs.csv')}
for r in read(Z/'tables/calls.csv'):
    if r['tag']in main and r['arm']in L:
        assert (r['status']=='ok')==bool(r['J']) and float(r['cpu_s'])>0 and (not r['J'] or float(r['upper_C'])<=80)
        data[r['tag'],r['arm']]=r
assert len(data)==12100
def ok(t,a):return data[t,a]['status']=='ok'
def val(t,a,k='J'):return float(data[t,a][k])
def mean(xs):
    v=list(xs)
    return fmean(v)if v else ''
def shared(ts,aa):return [t for t in ts if all(ok(t,a)for a in aa)]
def stat(ts,aa,**g):
    common=shared(ts,aa)
    for a in aa:
        times=[val(t,a,'cpu_s')for t in ts]
        solved=sum(ok(t,a)for t in ts)
        yield dict(**g,arm=a,n=len(ts),solved=solved,pct=solved*100/len(ts),common=len(common),
            mean_J=mean(val(t,a)for t in common),mean_mJ_req=mean(1000*val(t,a)/jobs[t]for t in common),
            CPU_ms=fmean(times)*1000,median_ms=median(times)*1000,wall_ms=mean(1000*val(t,a,'wall_s')for t in ts))
def pair(ts,other,ours='Hybrid',**g):
    a,b=ours,other
    com=shared(ts,[a,b]);A=sum(ok(t,a)for t in ts);B=sum(ok(t,b)for t in ts)
    sav=[100*(1-val(t,a)/val(t,b))for t in com]
    wins=sum(val(t,a)<val(t,b)-1e-6 for t in com);losses=sum(val(t,b)<val(t,a)-1e-6 for t in com)
    ca,cb=[fmean(val(t,x,'cpu_s')for t in ts)*1000 for x in [a,b]]
    return dict(**g,A=a,B=b,n=len(ts),solved_A=A,solved_B=B,only_A=A-len(com),only_B=B-len(com),common=len(com),
        J_A=mean(val(t,a)for t in com),J_B=mean(val(t,b)for t in com),saving_A_pct=mean(sav),
        A_wins=wins,ties=len(com)-wins-losses,B_wins=losses,CPU_A_ms=ca,CPU_B_ms=cb,CPU_saving_A_pct=100*(1-ca/cb))
def params(t):
    c=cases[t]
    return dict(tag=t,classes=dim(t),rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],scenes=len(c['counts']),ambient=c['ambient_C'])
def flat(t,aa):
    row=params(t)
    for a in aa:
        for k in ('status','J','upper_C','cpu_s','wall_s'):row[a+'_'+k]=data[t,a][k]
    return row
ts=sorted(main)
write(T/'main.csv',stat(ts,five))
write(T/'lit_pairs.csv',[pair(ts,a)for a in L])
write(T/'paired.csv',[dict(**flat(t,ab+L),classification=past[t]['classification'],common=int(all(ok(t,a)for a in five)))for t in ts])
write(T/'layout.csv',layout)
groups=collections.defaultdict(list);sets=collections.defaultdict(list)
for x in layout:
    assert key(cases[x['tag']])==x['input_key']
    groups[x['experiment'],x['classes'],x['level']].append(x['tag'])
    sets[x['experiment']].append(x['tag'])
assert set(sum(sets.values(),[]))==main and list(map(len,sets.values()))==[600,600,350]
write(T/'experiments.csv',[x for i,q in sets.items()for x in stat(q,five,experiment=i)])
write(T/'curves.csv',[x for (i,k,l),q in sorted(groups.items())for x in stat(q,five,experiment=i,classes=k,level=l)])
# Same input and cohort when comparing both local menus.
panels=dict(main=ts,rate=sets[1],deadline=sets[2],scenes=scenes,two=[t for t in ts if dim(t)==2],
            four=[t for t in ts if dim(t)==4],thermal=sorted(hset),validation=fresh,focus=sorted(focus))
for t in fresh:panels.setdefault(t.rsplit('_',1)[0],[]).append(t)
for dl in [21,23,25]:panels[f'focus{dl}']=[t for t in sorted(focus)if cases[t]['deadline_ms']==dl]
def delta(q,**g):
    p=pair(q,'Exact',**g)
    p.update(same_plan=sum(data[t,'Hybrid']['winner']==data[t,'Exact']['winner'] for t in shared(q,ab)),
        CPU_common_A_ms=mean(1000*val(t,'Hybrid','cpu_s')for t in shared(q,ab)),
        CPU_common_B_ms=mean(1000*val(t,'Exact','cpu_s')for t in shared(q,ab)))
    return p
write(T/'delta.csv',[delta(q,group=g)for g,q in panels.items()])
write(T/'level_delta.csv',[delta(q,experiment=i,classes=k,level=l)for (i,k,l),q in sorted(groups.items())])
write(T/'common_six.csv',[r for g in ('main','two','four','rate','deadline','scenes')for r in stat(panels[g],ab+L,group=g)])
write(T/'validation.csv',[dict(panel='focus' if t in focus else 'validation',**flat(t,ab))for t in fresh+sorted(focus)])
# Reconcile the previous miss list point by point, including outcomes outside that list.
old={x['tag']:x for x in read(P/'tables/failures.csv')}
prior_calls={(r['tag'],r['arm']):r for f in ['calls','focus_calls'] for r in read(P/'tables'/(f+'.csv'))}
assert set(old)=={t for t in ts if not ok(t,'Exact')}
assert collections.Counter(z['result']for z in old.values())==dict(miss=53,infeasible=64,unknown=9)
def changes(t):
    a,b=data[t,'Hybrid'],data[t,'Exact']
    before,after=ok(t,'Exact'),ok(t,'Hybrid')
    kind='gained'if after and not before else 'lost'if before and not after else 'retained'if after else 'neither'
    prev=old[t]['result']if t in old else 'solved'if before else 'outside'
    assert not (prev=='infeasible'and after)
    return dict(**params(t),previous=prev,transition=kind,Exact=b['status'],Hybrid=a['status'],
        first_empty=b['first_empty'],hybrid_empty=a['first_empty'],fallbacks=a['prefix_calls'],kept=a['prefix_kept'],
        required=a['prefix_required'],old_checks=b['checks'],checks=a['checks'],old_n=b['menu_n'],n=a['menu_n'],
        Unified=prior_calls[t,'Unified']['status'],End1=prior_calls[t,'End1']['status'],
        original_plan=b['winner'],new_plan=a['winner'])
write(T/'failures.csv',[changes(t)for t in ts if t in old or not ok(t,'Hybrid')])
write(T/'changed.csv',[dict(scope=g,**changes(t))for g in ['main','thermal','validation','focus']
                       for t in panels[g]if ok(t,'Exact')!=ok(t,'Hybrid')])
write(T/'recovery.csv',[changes(t)for t in ts if t in old and old[t]['result']=='miss'])
def diagnostic(q,**g):
    x=[changes(t)for t in q]
    return dict(**g,n=len(q),prefix=sum(int(z['fallbacks'])>0 for z in x),
        prefix_and_solved=sum(int(z['required'])for z in x),
        gains_regular=sum(z['transition']=='gained'and not int(z['required'])for z in x),
        gains_prefix=sum(z['transition']=='gained'and int(z['required'])for z in x),
        losses=sum(z['transition']=='lost'for z in x),
        **{a+'_'+s:sum(z[a]==s for z in x) for a in ab for s in ('empty','timing','temperature','proof')})
write(T/'diagnosis.csv',[diagnostic(q,group=g)for g,q in panels.items()])
cost=[]
for group,q in panels.items():
    common_menus=[t for t in q if all(data[t,a]['menu_n']for a in ab)]
    for a in ab:
        m=dict(group=group,arm=a,n=len(q),complete_menus=len(common_menus),
               avg_options_per_scene=mean(val(t,a,'menu_n')/len(cases[t]['counts']) for t in common_menus))
        for field in ['checks','seeds','tuned','certs','local_wall_ms','search_wall_ms','verify_wall_ms','dp_wall_ms']:
            m[field]=mean(val(t,a,field)for t in q)
        cost.append(m)
write(T/'cost.csv',cost)
def joint(q,l):
    for a,b in [('Exact','Independent'),('Hybrid','HIndependent')]:
        yield pair(q,b,a,scenes=l)
write(T/'joint.csv',[r for (_,k,l),q in sorted(groups.items()) if _==3 for r in joint(q,l)]+list(joint(scenes,'all')))
write(T/'joint_cases.csv',[flat(t,ab+['Independent','HIndependent'])for t in scenes])
heat=[]
for rate,amb in itertools.product([128,144,160,'all'],[25,30,35,40,'all']):
    q=[x['tag']for x in thermal if rate in ('all',x['rate'])and amb in ('all',x['ambient'])]
    for a,b in [('Exact','Reference'),('Hybrid','HReference')]:
        z=pair(q,b,a,rate=rate,ambient=amb);co=shared(q,[a,b])
        for letter,arm in [('A',a),('B',b)]:
            z[letter+'_rejected']=sum(data[t,arm]['status']=='temperature'for t in q)
            z[letter+'_anyhot']=sum(int(data[t,arm]['unsafe'])>0 for t in q)
            z[letter+'_peak_C']=mean(val(t,arm,'peak_C')for t in co)
        heat.append(z)
write(T/'heat.csv',heat)
write(T/'heat_cases.csv',[dict(**flat(x['tag'],ab+['Reference','HReference']),pair=x['pair'])for x in thermal])
by={(x['rate'],x['ambient'],x['pair']):x['tag']for x in thermal}
temps=[25,30,35,40]
stable=[(r,i)for r in [128,144,160]for i in range(1,51)if all(ok(by[r,a,i],x)for a in temps for x in ab+['Reference','HReference'])]
write(T/'heat_matched.csv',[pair([by[r,a,i]for r,i in stable],b,x,ambient=a)for a in temps
                             for x,b in [('Exact','Reference'),('Hybrid','HReference')]])
# Keep the historical comparison separate from the contemporaneous timings.
data.update({k:r for k,r in prior_calls.items()if k[1]in ('Unified','End1')})
write(T/'versions.csv',[pair(panels[g],b,group=g)for g in ['main','scenes','thermal','validation','focus']for b in ['Unified','End1']])
print('Summary',collections.Counter((r['previous'],r['transition'])for r in read(T/'failures.csv')))

"""Paired comparisons. All means over a shared, explicitly tabulated denominator."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import *
from statistics import fmean,median
L=['Zhou','Li','CAuWS','Yao-GE'];five=['Exact']+L;versions=['Exact','Unified','End1']
data={(r['tag'],r['arm']):r for r in read(T/'calls.csv')}
past={r['tag']:r for r in read(Z/'tables/inputs.csv') if r['tag']in main}
jobs={r['tag']:int(r['requests'])for r in read(T/'inputs.csv')}
for r in read(Z/'tables/calls.csv'):
    if r['tag']in main and r['arm']in L:
        assert (r['status']=='ok')==bool(r['J']) and float(r['cpu_s'])>0 and (not r['J'] or float(r['upper_C'])<=80)
        data[r['tag'],r['arm']]=r
assert len(data)==13000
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
def pair(ts,other,ours='Exact',**g):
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
write(T/'paired.csv',[dict(**flat(t,five),classification=past[t]['classification'],common=int(all(ok(t,a)for a in five)))for t in ts])
write(T/'layout.csv',layout)
groups=collections.defaultdict(list);sets=collections.defaultdict(list)
for x in layout:
    assert key(cases[x['tag']])==x['input_key']
    groups[x['experiment'],x['classes'],x['level']].append(x['tag'])
    sets[x['experiment']].append(x['tag'])
assert set(sum(sets.values(),[]))==main and list(map(len,sets.values()))==[600,600,350]
write(T/'experiments.csv',[x for i,q in sets.items()for x in stat(q,five,experiment=i)])
write(T/'curves.csv',[x for (i,k,l),q in sorted(groups.items())for x in stat(q,five,experiment=i,classes=k,level=l)])
write(T/'joint.csv',[pair(q,'Independent',scenes=l)for (i,k,l),q in sorted(groups.items()) if i==3]+[pair(scenes,'Independent',scenes='all')])
write(T/'joint_cases.csv',[flat(t,['Exact','Independent'])for t in scenes])
heat=[]
for rate,amb in itertools.product([128,144,160,'all'],[25,30,35,40,'all']):
    q=[x['tag']for x in thermal if rate in ('all',x['rate'])and amb in ('all',x['ambient'])]
    a,b='Exact','Reference'
    z=pair(q,b,rate=rate,ambient=amb);co=shared(q,[a,b])
    for arm in [a,b]:
        z[arm+'_rejected']=sum(data[t,arm]['status']=='temperature'for t in q)
        z[arm+'_anyhot']=sum(int(data[t,arm]['unsafe'])>0 for t in q)
        z[arm+'_cheap_hot']=sum(int(data[t,arm]['cheap_hot'])for t in q)
        z[arm+'_peak_C']=mean(val(t,arm,'peak_C')for t in co)
    z['same_plan']=sum(data[t,a]['winner']==data[t,b]['winner']for t in co)
    z['same_map']=sum(data[t,a]['mapping']==data[t,b]['mapping']for t in co)
    heat.append(z)
write(T/'heat.csv',heat)
write(T/'heat_cases.csv',[dict(**flat(x['tag'],['Exact','Reference']),pair=x['pair'])for x in thermal])
panels=dict(main=ts,two=[t for t in ts if dim(t)==2],four=[t for t in ts if dim(t)==4],scenes=scenes,
            heat=sorted(hset),fresh=fresh)
for t in fresh:panels.setdefault(t.rsplit('_',1)[0],[]).append(t)
write(T/'versions.csv',[x for g,q in panels.items()for x in stat(q,versions,group=g)])
write(T/'changes.csv',[pair(q,b,a,group=g)for g,q in panels.items() for a,b in itertools.combinations(versions,2)])
write(T/'version_levels.csv',[pair(q,b,experiment=i,classes=k,level=l)for (i,k,l),q in sorted(groups.items())for b in versions[1:]])
write(T/'validation.csv',[flat(t,versions)for t in fresh])
lost=[]
for t in ts:
    if ok(t,'Exact'):continue
    witness=[a for a in versions[1:]+L if ok(t,a)]
    status=past[t]['classification']
    assert not (status=='infeasible'and witness)
    result='miss' if witness or status in ('prior_witness','feasible')else status
    assert result in ['miss','infeasible','unknown']
    lost.append(dict(**params(t),stage=data[t,'Exact']['status'],first_empty=data[t,'Exact']['first_empty'],result=result,original=status,
             proof=past[t]['proof'],solved_by='|'.join(witness),Unified=data[t,'Unified']['status'],End1=data[t,'End1']['status']))
write(T/'failures.csv',lost)
counts=collections.Counter((r['classes'],r['rate'],r['deadline_ms'],r['scenes'],r['result'],r['stage'])for r in lost)
write(T/'failure_counts.csv',[dict(classes=k,rate=r,deadline_ms=d,scenes=m,result=y,stage=x,count=n)for (k,r,d,m,y,x),n in sorted(counts.items())])
print('failures',collections.Counter(x['result']for x in lost))
print('anchor',collections.Counter(r['arm']for r in data.values() if r.get('anchor')=='1'))
print('different thermal outcomes',[(t,data[t,'Exact']['status'],data[t,'Reference']['status'])for t in sorted(hset)if ok(t,'Exact')!=ok(t,'Reference')])
print('total records before focus',len(data))
# Fix the composition set over all temperatures as a sensitivity analysis.
by={(x['rate'],x['ambient'],x['pair']):x['tag']for x in thermal}
temps=[25,30,35,40]
stable=[(r,i)for r in [128,144,160]for i in range(1,51)if all(ok(by[r,a,i],x)for a in temps for x in ['Exact','Reference'])]
write(T/'heat_matched.csv',[pair([by[r,a,i]for r,i in stable],'Reference',ambient=a)for a in temps])
# Post-hoc samples are deliberately not merged into the main results or the first validation.
focus=json.loads((P/'focus.json').read_bytes())
cases.update(focus)
data.update({(r['tag'],r['arm']):r for r in read(T/'focus_calls.csv')})
jobs.update({r['tag']:int(r['requests'])for r in read(T/'focus_inputs.csv')})
focus_groups={d:[t for t in sorted(focus) if cases[t]['deadline_ms']==d] for d in [21,23,25]}
write(T/'focus.csv',[pair(q,b,deadline_ms=d)for d,q in focus_groups.items()for b in versions[1:]])
write(T/'focus_cases.csv',[flat(t,versions)for t in sorted(focus)])
diff=[]
for group,q in [('main',ts),('fresh',fresh),('focus',sorted(focus)),('thermal',sorted(hset))]:
    for t in q:
        for alt in versions[1:]:
            if ok(t,alt)==ok(t,'Exact'):continue
            rec=data[t,'Exact']
            diff.append(dict(group=group,**params(t),other=alt,Exact=rec['status'],alternative=data[t,alt]['status'],
                             first_empty=rec['first_empty'],checks=rec['checks'],Exact_hash=rec['winner'],other_hash=data[t,alt]['winner']))
write(T/'changed_cases.csv',diff)
print('New successes by End1',collections.Counter((x['group'],x['Exact'],x['first_empty'])for x in diff if x['other']=='End1'and x['alternative']=='ok'))

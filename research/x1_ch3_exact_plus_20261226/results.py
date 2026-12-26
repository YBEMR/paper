"""Paired comparisons. All means over a shared, explicitly tabulated denominator."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import *
T=out
from statistics import fmean,median
L=['Zhou','Li','CAuWS','Yao-GE'];five=['ExactPlus']+L;ab=['Exact','Hybrid','ExactPlus']
data={(r['tag'],r['arm']):r for r in read(T/'calls.csv')}
past={r['tag']:r for r in read(Z/'tables/inputs.csv') if r['tag']in main}
jobs={r['tag']:int(r['requests'])for r in read(T/'inputs.csv')}
for r in read(Z/'tables/calls.csv'):
    if r['tag']in main and r['arm']in L:
        assert (r['status']=='ok')==bool(r['J']) and float(r['cpu_s'])>0 and (not r['J'] or float(r['upper_C'])<=80)
        data[r['tag'],r['arm']]=r
assert len(data)==15350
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
def pair(ts,other,ours='ExactPlus',**g):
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
panels=dict(main=ts,rate=sets[1],deadline=sets[2],scenes=scenes,two=[t for t in ts if dim(t)==2],
            four=[t for t in ts if dim(t)==4],thermal=sorted(hset),validation=fresh,focus=sorted(focus))
for t in fresh:panels.setdefault(t.rsplit('_',1)[0],[]).append(t)
for dl in [21,23,25]:panels[f'focus{dl}']=[t for t in sorted(focus)if cases[t]['deadline_ms']==dl]
def delta(q,a,b,**g):
    p=pair(q,b,a,**g)
    com=shared(q,[a,b])
    p.update(same_plan=sum(data[t,a]['winner']==data[t,b]['winner']for t in com),
        CPU_common_A_ms=mean(1000*val(t,a,'cpu_s')for t in com),
        CPU_common_B_ms=mean(1000*val(t,b,'cpu_s')for t in com))
    return p
vs=[('ExactPlus','Exact'),('ExactPlus','Hybrid'),('Hybrid','Exact')]
write(T/'versions.csv',[r for g,q in panels.items()for r in stat(q,ab,group=g)])
write(T/'delta.csv',[delta(q,a,b,group=g)for g,q in panels.items()for a,b in vs])
write(T/'levels.csv',[r for (i,k,l),q in sorted(groups.items())for r in stat(q,ab,experiment=i,classes=k,level=l)])
write(T/'level_delta.csv',[delta(q,a,b,experiment=i,classes=k,level=l)for (i,k,l),q in sorted(groups.items())for a,b in vs])
write(T/'common_seven.csv',[r for g in ('main','two','four','rate','deadline','scenes')for r in stat(panels[g],ab+L,group=g)])
write(T/'validation.csv',[dict(panel='focus' if t in focus else 'validation',**flat(t,ab))for t in fresh+sorted(focus)])
old={x['tag']:x for x in read(P/'tables/failures.csv')}
assert set(old)=={t for t in ts if not ok(t,'Exact')}
assert collections.Counter(z['result']for z in old.values())==dict(miss=53,infeasible=64,unknown=9)
def change(t):
    a,h,p=[data[t,b]for b in ab]
    prev=old[t]['result']if t in old else 'solved'if ok(t,'Exact')else 'outside'
    assert not(prev=='infeasible'and any(ok(t,x)for x in ab))
    return dict(**params(t),previous=prev,Exact=a['status'],Hybrid=h['status'],ExactPlus=p['status'],
                old_first_empty=a['first_empty'],calls=p['prefix_calls'],kept=p['prefix_kept'],edges=p['prefix_edges'],
                checks=p['checks'],prefix_required=p['prefix_required'],unchanged=p['same_as_exact'],
                old_plan=a['winner'],hybrid_plan=h['winner'],plus_plan=p['winner'])
write(T/'failures.csv',[change(t)for t in ts if not all(ok(t,x)for x in ab)])
write(T/'recovery.csv',[change(t)for t in ts if t in old and old[t]['result']=='miss'])
write(T/'changed.csv',[dict(scope=g,**change(t))for g in ['main','thermal','validation','focus']
                       for t in panels[g]if len({ok(t,a)for a in ab})>1])
losses={r['tag'] for r in read(H/'tables/lost_inputs.csv')}
assert losses=={t for t in cases if ok(t,'Exact')and not ok(t,'Hybrid')}
assert all(ok(t,'ExactPlus')and data[t,'ExactPlus']['same_as_exact']=='1'for t in losses)
write(T/'long15.csv',[dict(scope='main' if t in main else 'validation',**change(t))for t in sorted(losses)])
def compare(q,**g):
    p,h='ExactPlus','Hybrid'
    got=lambda t,a:not ok(t,'Exact')and ok(t,a)
    return dict(**g,n=len(q),triggered=sum(int(data[t,p]['prefix_calls'])>0 for t in q),
            filled=sum(int(data[t,p]['prefix_calls'])>0 and data[t,p]['status']!='empty'for t in q),
            same_as_exact=sum(int(data[t,p]['same_as_exact'])for t in q),
            prior_ok=sum(ok(t,'Exact')for t in q),kept_ok=sum(ok(t,'Exact')and ok(t,p)for t in q),
            recovered_both=sum(got(t,p)and got(t,h)for t in q),new_plus_only=sum(got(t,p)and not ok(t,h)for t in q),
            new_hybrid_only=sum(got(t,h)and not ok(t,p)for t in q),
            hybrid_lost=sum(ok(t,'Exact')and not ok(t,h)for t in q),
            **{a+'_'+s:sum(data[t,a]['status']==s for t in q)for a in ab for s in ('ok','empty','timing','temperature','proof')})
write(T/'diagnosis.csv',[compare(q,group=g)for g,q in panels.items()])
write(T/'recovery_levels.csv',[compare(q,experiment=i,classes=k,level=l)for (i,k,l),q in sorted(groups.items())])
# Split the cost of formerly early failures from the cost on unchanged inputs.
cost=[]
for group,q in panels.items():
    for a in ab:
        m=dict(group=group,arm=a,n=len(q),triggered=sum(int(data[t,a]['prefix_calls'])>0 for t in q))
        for field in ['checks','seeds','tuned','certs','prefix_calls','prefix_edges','local_wall_ms','search_wall_ms','verify_wall_ms','dp_wall_ms']:
            m[field]=mean(val(t,a,field)for t in q)
        cost.append(m)
write(T/'cost.csv',cost)
buckets=collections.defaultdict(list)
for t in ts:
    a=data[t,'ExactPlus']
    g=('filled_and_solved'if ok(t,'ExactPlus')else 'still_failed')if int(a['prefix_calls'])else 'no_supplement'
    buckets[g].append(t)
write(T/'cost_split.csv',[r for g,q in sorted(buckets.items())for r in stat(q,ab,group=g)])
write(T/'supplement.csv',[change(t)for t in sorted(cases)if int(data[t,'ExactPlus']['prefix_calls'])])
# Independent and reference comparisons never mix two different local rules.
ind=['Independent','HIndependent','PIndependent']
ref=['Reference','HReference','PReference']
def joint(q,l):
    for a,b in zip(ab,ind):yield delta(q,a,b,scenes=l)
write(T/'joint.csv',[r for (i,k,l),q in sorted(groups.items()) if i==3 for r in joint(q,l)]+list(joint(scenes,'all')))
write(T/'joint_cases.csv',[flat(t,ab+ind)for t in scenes])
heat=[]
for rate,amb in itertools.product([128,144,160,'all'],[25,30,35,40,'all']):
    q=[x['tag']for x in thermal if rate in ('all',x['rate'])and amb in ('all',x['ambient'])]
    for a,b in zip(ab,ref):
        z=pair(q,b,a,rate=rate,ambient=amb);co=shared(q,[a,b])
        for letter,arm in [('A',a),('B',b)]:
            z[letter+'_rejected']=sum(data[t,arm]['status']=='temperature'for t in q)
            z[letter+'_anyhot']=sum(int(data[t,arm]['unsafe'])>0 for t in q)
            z[letter+'_peak_C']=mean(val(t,arm,'peak_C')for t in co)
        heat.append(z)
write(T/'heat.csv',heat)
write(T/'heat_cases.csv',[dict(**flat(x['tag'],ab+ref),pair=x['pair'])for x in thermal])
by={(x['rate'],x['ambient'],x['pair']):x['tag']for x in thermal}
temps=[25,30,35,40]
stable=[(r,i)for r in [128,144,160]for i in range(1,51)if all(ok(by[r,a,i],x)for a in temps for x in ab+ref)]
write(T/'heat_matched.csv',[pair([by[r,a,i]for r,i in stable],b,x,ambient=a)for a in temps for x,b in zip(ab,ref)])
print('Summary',compare(ts))

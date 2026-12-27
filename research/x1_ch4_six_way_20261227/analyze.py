"""Matched energy comparisons. Use every input, including failures, for time and success."""
import statistics as st,math,itertools,csv,random
from collections import Counter
import records as b
def mean(x):
    values=list(x)
    return st.fmean(values)if values else None
def pct(xs,q):return sorted(xs)[math.ceil(q*len(xs))-1]if xs else None
def groups():
    p={'all':b.tags}
    for a in ('rate','deadline','scenes','thermal'):
        rows=[r for r in b.m['layout']if r['axis']==a]if a!='thermal'else b.m['thermal']
        p[a]=[r['tag']for r in rows]
        for r in rows:
            level=r['ambient']if a=='thermal'else r['level']
            k=r.get('classes',2)
            p.setdefault(f'{a}_{level}',[]).append(r['tag'])
            if a in ('rate','deadline'):p.setdefault(f'{a}_{level}_k{k}',[]).append(r['tag'])
    p['main']=sorted({r['tag']for r in b.m['layout']})
    p['tight']=[t for t in p['deadline']if b.cases[t]['deadline_ms']<=25]
    for v in (128,144,160):p[f'hot_{v}']=[t for t in p['thermal_40']if sum(b.cases[t]['counts'][0])==v]
    for k in (2,4):p[f'k{k}']=[t for t in b.tags if len(b.cases[t]['counts'][0])==k]
    assert [len(p[n])for n in ['main','thermal','tight','thermal_40']]==[1400,600,400,150]
    assert all(len(v)==len(set(v)) for v in p.values())
    return p
def collapse(z):
    w=z['winner'];q=z['cert'].get(w)
    a=z.get('attempts',[])
    return dict(status=z['status'],cpu=z['cpu']*1000,wall=z['wall']*1000,core=z['core'],
        J=q[1]if w else None,peak=q[2]if w else None,upper=q[3]if w else None,winner=w,
        tries=len(a)if a else len(z.get('pairs',[])),certs=len(z['cert']),
        calls=sum(r.get('stats',{}).get('milp_calls',0)for r in a),
        limits=sum(r.get('stats',{}).get('limits',0)for r in a),
        budget=sum(r.get('why')in ('search wall-clock limit','budget')for r in a))
def co(ts,arms):return [t for t in ts if all(data[t][a]['winner']for a in arms)]
def energy(t,a):return data[t][a]['J']
def compare(label,ts,x,same):
    # The two savings use the exact same comparator and denominator for every input.
    u=[100*(1-energy(t,'F4')/energy(t,x)) for t in same]
    v=[100*(1-energy(t,'Freq2')/energy(t,x)) for t in same]
    i,j=mean(u),mean(v)
    e=[mean(energy(t,a)for t in same)for a in ['F4','Freq2',x]]
    solved={a:{t for t in ts if energy(t,a)}for a in ('F4','Freq2',x)}
    win=sum(energy(t,'Freq2')<energy(t,x)-1e-6 for t in same)
    lose=sum(energy(t,'Freq2')>energy(t,x)+1e-6 for t in same)
    return dict(panel=label,reference=x,n=len(ts),matched=len(same),mixed_J=e[0],fast_J=e[1],ref_J=e[2],
        mixed_saving_pct=i,fast_saving_pct=j,loss_pp=i-j if same else None,
        retained_pct=100*j/i if same and i>0 else None,
        mixed_sum_saving_pct=100*(1-e[0]/e[2])if same else None,
        fast_sum_saving_pct=100*(1-e[1]/e[2])if same else None,
        wins=win,ties=len(same)-win-lose,losses=lose,fast_only=len(solved['Freq2']-solved[x]),ref_only=len(solved[x]-solved['Freq2']),
        mean_cpu_ratio_ref_fast=mean(data[t][x]['cpu']for t in ts)/mean(data[t]['Freq2']['cpu']for t in ts))
def summarize(label,ts,same,a):
    records=[data[t][a]for t in ts];cpu=[r['cpu']for r in records]
    count=Counter(x['status']for x in records)
    return dict(panel=label,arm=a,n=len(ts),solved=count['ok'],rate_pct=100*count['ok']/len(ts),common=len(same),
        common_J=mean(energy(t,a)for t in same),mean_cpu_ms=mean(cpu),median_cpu_ms=st.median(cpu),p90_cpu_ms=pct(cpu,.90),
        mean_wall_ms=mean(r['wall']for r in records),proof=count['proof'],empty=count['empty'],timing=count['timing'],
        temperature=count['temperature']+count['thermal'],no_plan=count['none'],milp_calls=sum(x['calls']for x in records),
        milp_limits=sum(x['limits']for x in records),with_limit=sum(x['limits']>0 for x in records),
        success_with_limit=sum(x['limits']>0 and x['status']=='ok'for x in records),setting_limits=sum(x['budget']for x in records))
def run():
    for t,d in b.readall():data[t]={a:collapse(z)for a,z in d.items()}
    panels=groups()
    summary=[];paired=[];common=[];trend=[];counts=[];full=[]
    for name,ts in panels.items():
        same=co(ts,b.arms)
        for a in b.arms:summary.append(summarize(name,ts,same,a))
        for x in b.lit:
            paired.append(compare(name,ts,x,co(ts,['F4','Freq2',x])))
            common.append(compare(name,ts,x,same))
        both=co(ts,b.ours)
        u=[100*(energy(t,'Freq2')/energy(t,'F4')-1)for t in both]
        trend.append(dict(panel=name,n=len(ts),matched=len(both),mixed_J=mean(energy(t,'F4')for t in both),
            fast_J=mean(energy(t,'Freq2')for t in both),mean_cost_pct=mean(u),p95_cost_pct=pct(u,.95),above_one=sum(x>1 for x in u),
            cpu_cut_pct=100*(1-mean(data[t]['Freq2']['cpu']for t in ts)/mean(data[t]['F4']['cpu']for t in ts))))
    for t in b.tags:
        c=b.cases[t]
        r=dict(tag=t,classes=len(c['counts'][0]),scenes=len(c['counts']),rate=sum(c['counts'][0]),
               deadline_ms=c['deadline_ms'],ambient_C=c['ambient_C'],six_ok=int(all(z['winner']for z in data[t].values())))
        for a,z in data[t].items():
            for key in ('status','J','cpu','upper'):r[a+'_'+('cpu_ms'if key=='cpu'else key)]=z[key]
        for x in ('calls','limits','budget','core'):r['CAuWS_'+x]=data[t]['CAuWS'][x]
        full.append(r)
    for k in range(9):
        ts=[t for t in b.tags if data[t]['CAuWS']['core']==k]
        if ts:counts.append(summarize('core_'+str(k),ts,co(ts,b.arms),'CAuWS'))
    for name,test in [('no_MILP_time_limit',False),('has_MILP_time_limit',True)]:
        ts=[t for t in b.tags if bool(data[t]['CAuWS']['limits'] or data[t]['CAuWS']['budget'])==test]
        if ts:paired.append(compare(name,ts,'CAuWS',co(ts,b.ours+['CAuWS'])))
    b.write('summary',summary[:6]);b.write('panels',summary)
    b.write('energy',paired);b.write('six_common',common);b.write('acceleration',trend)
    b.write('paired',full);b.write('cauws_cores',counts)
    print('PASS',len(full),'inputs,',len(full)*6,'calls, intersection',len(co(b.tags,b.arms)))
data={}
if __name__=='__main__':run()

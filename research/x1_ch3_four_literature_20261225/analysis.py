"""Compute paired energy, coverage and inclusive CPU/wall time from the archived runs."""
from pathlib import Path
import sys,statistics as st,math,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import v,parts,records,core,ca,supp,groups

EPS=1.e-6
main=v.names
names=(*main,'YaoSeed')
others=names[1:]
def win(z):return bool(z['winner'])
def avg(a):return st.mean(a) if a else ''
def med(a):return st.median(a)if a else ''
def rate(a,b):return 100*a/b if b else ''
def pct(a,b):return 100*(1-a/b)if b else ''
def quantile95(a):return sorted(a)[math.ceil(.95*len(a))-1] if a else ''
def flag(x):return 'lower'if x>EPS else 'higher'if x< -EPS else 'tie'
def group(t):return v.d.series(t)
def cohort(t):return 'extra100' if t.startswith('H') else 'original450'
def sections():
    for name in ['original450','extra100']:
        ts=[t for t in v.cases if cohort(t)==name]
        yield name,ts
        if name=='original450':
            yield 'original_2x2',[t for t in ts if t[0]!='L' and '2_' in t[:3]]
            yield 'original_2x4',[t for t in ts if t.startswith('N4')]
            yield 'original_8x2',[t for t in ts if t.startswith('L')]
    for g in groups:yield g,[t for t in v.cases if group(t)==g]

def simplify(t,r):
    a=r['arm']
    z=r['cert'].get(r['winner'],{})
    q=r.get('attempts',[])
    ga=q[0] if a.startswith('Yao')and q else {}
    trace=ga.get('trace',[])
    seed=ga.get('greedy_cert')or {}
    stats=collections.Counter()
    for u in q:stats.update(u.get('stats',{}))
    br=r.get('row',{})
    greedy_J=seed.get('J','') if seed.get('safe') else ''
    # Solver visits in CAuWS and chromosome counts in Yao are different units.
    return dict(tag=t,arm=a,trial=r['trial'],status=r['status'],winner=r['winner']or'',
        J=z.get('J',''),peak_C=z.get('peak',''),upper_C=z.get('upper',''),switches=z.get('sw',''),
        cpu_s=r['cpu'],wall_s=r['wall'],kept_plans=len(r['cert']),attempts=len(q),
        initial=len(br.get('initial',[])),checks=br.get('checks',''),resume=int(br.get('resume',0)),
        valid_attempts=sum('id'in u for u in q),rejected=sum('rejected'in u for u in q),
        milp_calls=stats['milp_calls'],milp_limits=stats['limits'],incumbents=stats['incumbents'],
        block_hits=stats['model_reuse'],thermal_resolves=stats['thermal_resolves'],
        setting_limits=sum(u.get('why')=='search wall-clock limit' for u in q),
        seed=ga.get('seed',''),evaluations=100*len(trace),unique_timed=ga.get('unique_timed',''),
        timed=sum(x[1]for x in trace),safe=sum(x[2]for x in trace),
        longest_prefix=max((x[0] for x in trace),default=''),greedy_J=greedy_J,
        greedy_saved_pct=pct(z['J'],greedy_J)if z and greedy_J else '',
        envelope=ga.get('envelope','standard')if ga and a=='YaoSeed'else '')

def inventory():
    hist={(r['tag'],r['arm']):r for r in v.csvread(v.F/'tables/records.csv.xz')if r['tag'] in v.cases and r['arm']in ['Zhou','Li','cauws']}
    assert len(hist)==300
    old={r['tag']:r for r in v.csvread(v.PR/'tables/paired.csv')}
    assert len(old)==450
    rows={};reg=[];params=[]
    for path,tags,arms in parts():
        for t,runs in records(path,tags,arms):
            for r in runs:
                n=r['arm']
                key=(t,n,r['trial'])
                assert key not in rows
                z=rows[key]=simplify(t,r)
                if n=='CAuWS':
                    for i,a in enumerate(r['attempts']):
                        st_=a['stats']
                        h=a.get('id')
                        cert=r['cert'].get(h,{})
                        params.append(dict(tag=t,setting=i,width=a['setting'][0],pace=a['setting'][1],
                            cause=a.get('why')or('ok'if cert.get('safe')else'thermal'),elapsed_s=a['elapsed'],
                            milp=st_.get('milp_calls',0),limits=st_.get('limits',0),
                            incumbents=st_.get('incumbents',0),reused=st_.get('model_reuse',0),
                            thermal_resolves=st_.get('thermal_resolves',0),plan=h or '',
                            J=cert.get('J',''),safe=int(bool(cert.get('safe'))),
                            winner=int(bool(h) and h==z['winner'])))
                o=None
                if n=='Bridge'and t in old:
                    b=old[t]
                    o=(b['Bridge']=='ok',b['Bridge_winner'],b['Bridge_J'])
                    assert z['status']==b['Bridge']
                k=t,'cauws' if n=='CAuWS'else n
                if k in hist:
                    b=hist[k]
                    assert b['jobs']==r['jobs']
                    o=b['status']=='safe',b['winner'],b['J']
                if o:
                    ok,h,J=o
                    reg.append(dict(tag=t,arm=n,old_winner=h,new_winner=z['winner'],
                        same_solved=int(ok==win(z)),same_plan=int(h==z['winner']),
                        old_J=J,new_J=z['J'],delta_J=z['J']-float(J) if J and win(z) else ''))
                    if n!='CAuWS':
                        assert ok==win(z) and h==z['winner']
                        if h:assert abs(float(J)-z['J'])<1e-6
    assert len(rows)==5500 and len(reg)==750
    v.write('calls.csv',[rows[k]for k in sorted(rows)])
    v.write('regression.csv',sorted(reg,key=lambda r:(r['tag'],r['arm'])))
    v.write('parameters.csv',sorted(params,key=lambda r:(r['tag'],r['setting'])))
    for a in ('Bridge','Zhou','Li','CAuWS'):
        x=[r for r in reg if r['arm']==a]
        print('regression',a,len(x),sum(r['same_solved'] for r in x),sum(r['same_plan'] for r in x))
    return rows

def pair(B,A):
    if win(A) and win(B):
        s=pct(B['J'],A['J'])
        return s,flag(s)
    return '',('Bridge_only' if win(B) else 'other_only' if win(A)else 'neither')

def metrics(g,n,ts,D,cls):
    rows=[D[t,n,0] for t in ts]
    base=[D[t,'Bridge',0] for t in ts]
    solved=sum(map(win,rows))
    both=[(b,z)for b,z in zip(base,rows)if win(b)and win(z)]
    feasible=sum(cls[t]['classification']=='feasible' for t in ts)
    assert feasible>=solved
    sa=[pct(b['J'],z['J']) for b,z in both]
    nb=sum(map(win,base))
    B=math.fsum(b['J']for b,z in both)
    E=math.fsum(z['J'] for b,z in both)
    return dict(group=g,arm=n,N=len(ts),solved=solved,rate_pct=rate(solved,len(ts)),
        feasible=feasible,coverage_pct=rate(solved,feasible),common=len(both),
        Bridge_only=nb-len(both),other_only=solved-len(both),neither=len(ts)-nb-solved+len(both),
        mean_saved_pct=avg(sa),median_saved_pct=med(sa),Bridge_sum_J=B if both else '',
        other_sum_J=E if both else '',pooled_saved_pct=pct(B,E),
        lower=sum(x>EPS for x in sa),tie=sum(abs(x)<=EPS for x in sa),higher=sum(x< -EPS for x in sa),
        min_saved_pct=min(sa,default=''),max_saved_pct=max(sa,default=''),
        worst_tag=both[sa.index(min(sa))][0]['tag']if sa else '',
        best_tag=both[sa.index(max(sa))][0]['tag']if sa else '',
        max_upper_C=max((z['upper_C']for z in rows if win(z)),default=''),
        proof=sum(z['status']=='proof'for z in rows),no_result=sum(not win(z) and z['status']!='proof'for z in rows))

def clock(g,n,ts,D,label):
    a=[D[t,n,0]for t in ts]
    b=[D[t,'Bridge',0]for t in ts]
    u=[r['cpu_s']for r in a]
    wall=[r['wall_s']for r in a]
    base=[r['cpu_s']for r in b]
    return dict(group=g,arm=n,scope=label,N=len(ts),
        cpu_sum_s=math.fsum(u)if u else '',cpu_mean_s=avg(u),cpu_median_s=med(u),
        cpu_p95_s=quantile95(u),cpu_max_s=max(u,default=''),wall_mean_s=avg(wall),
        wall_median_s=med(wall),wall_p95_s=quantile95(wall),wall_max_s=max(wall,default=''),
        Bridge_mean_s=avg(base),Bridge_cpu_saved_pct=pct(math.fsum(base),math.fsum(u)),
        other_over_Bridge=math.fsum(u)/math.fsum(base)if u else '',
        Bridge_faster=sum(y<x for x,y in zip(u,base)),
        max_cpu_tag=a[u.index(max(u))]['tag']if u else '')

def diagnostics(D,cls):
    # CAuWS may have incumbents from locally capped MILPs. Show the cases
    # untouched by either timeout separately, without selecting a different winner.
    sens=[]
    for group_name,ts in sections():
        def affected(t):
            z=D[t,'CAuWS',0]
            return bool(z['milp_limits'] or z['setting_limits'])
        for label,split in [('capped',True),('uncapped',False)]:
            tt=[t for t in ts if affected(t)==split]
            sens.append(dict(condition=label,**metrics(group_name,'CAuWS',tt,D,cls)))
    v.write('cauws_sensitivity.csv',sens)
    # Time standardization for the supplementary GA. Do not change any winner.
    tight={z['tag']:z for z in v.csvread(v.T/'envelope.csv')}
    layout={str(k):sorted(t for t,c in v.cases.items() if len(c['counts'][0])==k
                       and D[t,'YaoSeed',0]['envelope']=='standard')for k in (2,4)}
    assert layout==v.read(v.P/'seed_layout.json') and set(tight)==set(sum(layout.values(),[]))
    rows=[]
    for group_name,ts in sections():
        x=[D[t,'YaoSeed',0] for t in ts]
        times=[float(tight[t]['tight_cpu']) if t in tight else D[t,'YaoSeed',0]['cpu_s'] for t in ts]
        greedy=[z for z in x if z['greedy_J']]
        gains=[z['greedy_saved_pct'] for z in greedy if win(z)]
        rows.append(dict(group=group_name,N=len(ts),greedy_safe=len(greedy),
                         seed_safe=sum(win(z)for z in x),common=len(gains),better=sum(s>EPS for s in gains),
                         extra_seed=sum(win(z)and not z['greedy_J'] for z in x),
                         lost_seed=sum(not win(z)for z in greedy),mean_saved_vs_greedy_pct=avg(gains),
                         median_saved_vs_greedy_pct=med(gains),tight_cpu_mean_s=avg(times),
                         tight_cpu_median_s=med(times),rechecked=sum(t in tight for t in ts),
                         mismatches=sum(int(tight[t]['same_hash'])==0 for t in ts if t in tight)))
    v.write('greedy_control.csv',rows)

def main_report(D,cls):
    diagnostics(D,cls)
    pairs=[];quality=[];times=[];intersection=[];overhead=[];coverage=[];seeds=[]
    for t,c in v.cases.items():
        B=D[t,'Bridge',0]
        row=dict(tag=t,set=cohort(t),series=group(t),scenes=len(c['counts']),classes=len(c['counts'][0]),
            requests=cls[t]['requests'],rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],
            classification=cls[t]['classification'])
        for n in names:
            z=D[t,n,0]
            row.update({n:z['status'],n+'_J':z['J'],n+'_cpu_s':z['cpu_s'],n+'_upper_C':z['upper_C']})
            if n!='Bridge':row[n+'_saved_pct'],row[n+'_outcome']=pair(B,z)
        pairs.append(row)
    for g,ts in sections():
        successes=lambda t,n:win(D[t,n,0])
        feasible=[t for t in ts if cls[t]['classification']=='feasible']
        ca_touched=[t for t in ts if D[t,'CAuWS',0]['milp_limits'] or D[t,'CAuWS',0]['setting_limits']]
        common={key:[t for t in ts if all(successes(t,n)for n in arms)] for key,arms in [
                ('all_five',main),('Bridge_Zhou_Li_CAuWS',main[:-1]),
                ('with_seed_instead',(*main[:-1],'YaoSeed'))]}
        for key,tt in common.items():
            cohort_names=main if key=='all_five' else main[:-1] if key.startswith('Bridge')else (*main[:-1],'YaoSeed')
            for n in cohort_names:
                zz=metrics(g,n,tt,D,cls)
                intersection.append(dict(set=key,**zz))
        for n in names:
            joint=[t for t in ts if successes(t,n) and successes(t,'Bridge')]
            quality.append(metrics(g,n,ts,D,cls))
            for label,tt in [('all',ts),('common',joint),('feasible',feasible),('infeasible',[t for t in ts if t not in feasible])]:
                times.append(clock(g,n,tt,D,label))
            rows=[D[t,n,0]for t in ts]
            def total(key):return sum(z[key] for z in rows if z[key]!='')
            overhead.append(dict(group=g,arm=n,N=len(ts),kept=total('kept_plans'),attempts=total('attempts'),
                rejected=total('rejected'),milp_calls=total('milp_calls'),milp_limits=total('milp_limits'),
                incumbents=total('incumbents'),thermal_resolves=total('thermal_resolves'),
                setting_limits=total('setting_limits'),affected_inputs=len(ca_touched) if n=='CAuWS' else '',
                evaluations=total('evaluations'),timed=total('timed'),safe=total('safe'),
                greedy_safe=sum(bool(z['greedy_J'])for z in rows),
                vs_greedy_mean_pct=avg([z['greedy_saved_pct'] for z in rows if z['greedy_saved_pct']!='']),
                lognorm=sum(z['envelope']=='lognorm'for z in rows),
                direct=sum(z['envelope']=='standard'for z in rows)))
        for i in range(5):
            reps=[D[t,'Yao',i]for t in ts]
            seeds.append(dict(group=g,trial=i,N=len(ts),solved=sum(map(win,reps)),
                searched=sum(bool(z['evaluations'])for z in reps),
                evaluated=sum(z['evaluations'] for z in reps),timed=sum(z['timed'] for z in reps),
                safe=sum(z['safe'] for z in reps),ever_safe=sum(bool(z['safe']) for z in reps),
                cpu_mean_s=avg([z['cpu_s'] for z in reps]),wall_mean_s=avg([z['wall_s'] for z in reps])))
        pattern=collections.Counter((cls[t]['classification'],tuple(int(successes(t,n))for n in names)) for t in ts)
        for (category,p),count in sorted(pattern.items()):
            coverage.append(dict(group=g,classification=category,**dict(zip(names,p)),count=count))
    for key,rows in [('paired',pairs),('comparison',quality),('timing',times),('intersection',intersection),
                     ('overhead',overhead),('coverage',coverage),('seeds',seeds)]:v.write(key+'.csv',rows)
    for z in quality[:12]:
        print(z['group'],z['arm'],z['solved'],z['common'],z['mean_saved_pct'],z['higher'])

if __name__=='__main__':
    cls={r['tag']:r for r in v.csvread(v.T/'feasibility.csv')}
    assert set(cls)==set(v.cases) and all(r['classification']!='unknown'for r in cls.values())
    main_report(inventory(),cls)

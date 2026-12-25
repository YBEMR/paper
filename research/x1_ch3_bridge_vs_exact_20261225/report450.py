"""Joint summaries. Means of paired percentages and ratios of sums are distinct."""
import sys,math
from pathlib import Path
from collections import Counter
from math import fsum
from statistics import mean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive450 import read,write,parts,parse,names,d
EPS=1e-6

def delta(x,y):
    return 100*(1-y/x) if x else None

def collect():
    labels={r['tag']:r for r in read(d.T/'feasibility.csv')}
    cert={(r['tag'],r['plan']):r for r in read(d.T/'certificates.csv.xz')}
    # Previous results are for integrity checks only. No old timing is reused.
    d.pin(d.F/'tables/per_case.csv.xz','b458c54f514fc9628673470611144b3d6a18004156359b9d823a16e70521f129')
    history=[r for r in read(d.F/'tables/per_case.csv.xz') if r['group']=='confirm' and
             float(r['limit_C'])==80 and r['tag'] in d.cases]
    guard={r['tag']:r for r in history if r['arm']=='Guard'}
    both={r['tag']:r for r in history if r['arm']=='Both'}
    prior={r['tag']:r for r in read(d.S/'fresh50/tables/records.csv.xz')
           if r['arm']=='Exact' and r['tag'] in d.cases}
    assert len(labels)==len(guard)==len(both)==450 and len(prior)==100
    rows=[]; trows=[]; ids=set()
    for path,tags in parts():
        for q in parse(path,tags):
            t=q['tag']; c=d.cases[t]; desc=labels[t]; g=guard[t]
            x,y=[q['arms'][n] for n in names]
            assert desc['jobs']==x['jobs']==y['jobs']
            assert desc['Exact']==x['status'] and desc['Bridge']==y['status']
            assert abs(x['past']-y['past'])<1e-6 and abs(x['inlet']-y['inlet'])<1e-6
            assert set(q['cert'])==set(q['plans'])
            ids.update((t,h)for h in q['cert'])
            if t in prior:
                z=prior[t]
                assert z['winner']==(x['winner']or '') and (not z['jobs'] or z['jobs']==x['jobs'])
                if x['winner']:assert abs(float(z['J'])-q['cert'][x['winner']]['J'])<1e-6
            same=(g['winner']==(y['winner']or '') and g['status']==y['status'])
            if 'join' not in y:assert same
            if y['winner'] and same:assert abs(float(g['J'])-q['cert'][y['winner']]['J'])<1e-6
            r=dict(tag=t,series=d.series(t),scenes=len(c['counts']),classes=len(c['counts'][0]),
                   rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],classification=desc['classification'],
                   Exact=x['status'],Bridge=y['status'],previous_Guard_same=int(same),joint_trigger=int('join'in y),
                   patch_calls=len(y['patch']),patch_used=sum(bool(a['chosen'])for a in y['patch']),
                   local_trials=y['local'],resume=int(y['resume']),exact_previous_checked=int(t in prior))
            for name,a in q['arms'].items():
                h=a['winner'];v=cert[t,h] if h else None
                if v:
                    assert int(v['valid']) and abs(float(v['J'])-q['cert'][h]['J'])<1e-6
                r[name+'_J']=float(v['J']) if v else None
                r[name+'_upper_C']=float(v['upper']) if v else None
                r[name+'_winner']=h
                r[name+'_map']=q['cert'][h]['mapping'] if v else None
                r[name+'_checks']=a['checks']
                r[name+'_seeds']=len(a['initial'])
                r[name+'_tuned']=len(a['after'])
                r[name+'_certs']=len(set(a['initial']+a['after']))
                r[name+'_cpu_s']=mean(run[name]['cpu'] for run in q['times'])
            r['saved_pct']=None
            if x['winner'] and y['winner']:
                p=delta(r['Exact_J'],r['Bridge_J'])
                r['saved_pct']=p
                r['outcome']='lower' if p>EPS else ('higher' if p < -EPS else 'equal')
            else:r['outcome']='gain' if y['winner'] else ('loss' if x['winner'] else 'neither')
            r['cpu_saved_pct']=delta(r['Exact_cpu_s'],r['Bridge_cpu_s'])
            z=both[t]
            r['prior_Both_hash']=z['winner']
            r['prior_Both_J']=float(z['J']) if z['winner'] else None
            r['prior_Both_saved_vs_Exact_pct']=delta(r['Exact_J'],r['prior_Both_J']) if r['prior_Both_J'] else None
            rows.append(r)
            for i,h in enumerate(q['times'],1):
                e,b=h['Exact'],h['Bridge']
                trows.append(dict(tag=t,trial=i,first=h['first'],lane=h['lane'],Exact_cpu=e['cpu'],
                         Bridge_cpu=b['cpu'],Exact_wall=e['wall'],Bridge_wall=b['wall'],
                         Exact_inner=e['core_cpu'],cpu_saved_pct=delta(e['cpu'],b['cpu'])))
    assert set(cert)==ids and len({r['tag']for r in rows})==len(rows)==450
    return rows,trows

def groups(rows):
    yield 'all450',rows
    for label,f in [('double400',lambda r:r['scenes']==2),
                    ('two_class_double250',lambda r:r['classes']==r['scenes']==2),
                    ('four_class150',lambda r:r['classes']==4),
                    ('prior100',lambda r:r['tag'][0]=='F'),
                    ('new300',lambda r:r['tag'][0]=='N')]:
        yield label,[r for r in rows if f(r)]
    for s in sorted({r['series']for r in rows}):
        yield s,[r for r in rows if r['series']==s]

def quality(label,rows):
    common=[r for r in rows if r['saved_pct'] is not None]
    v=[r['saved_pct'] for r in common]
    count=Counter(r['outcome'] for r in rows)
    n=len(rows)
    x=len(common)+count['loss']; y=len(common)+count['gain']
    a=fsum(r['Exact_J']for r in common); b=fsum(r['Bridge_J']for r in common)
    return dict(group=label,n=n,Exact=x,Bridge=y,Exact_pct=100*x/n,Bridge_pct=100*y/n,
           gain_pp=100*(y-x)/n,gains=count['gain'],losses=count['loss'],neither=count['neither'],
           common=len(v),lower=count['lower'],equal=count['equal'],higher=count['higher'],
           mean_saved_pct=mean(v),median_saved_pct=median(v),min_saved_pct=min(v),max_saved_pct=max(v),
           Exact_common_J=a,Bridge_common_J=b,total_saved_pct=delta(a,b),
           mean_diff_J=(a-b)/len(v),equal_plan=sum(r['Exact_winner']==r['Bridge_winner']for r in common),
           equal_mapping=sum(r['Exact_map']==r['Bridge_map']for r in common),
           best=max(common,key=lambda r:r['saved_pct'])['tag'],worst=min(common,key=lambda r:r['saved_pct'])['tag'])

def effort(label,rows):
    out=dict(group=label,n=len(rows))
    for n in names:
        for f in ['checks','seeds','tuned','certs']:
            k=n+'_'+f
            out[k]=sum(r[k]for r in rows)
    for k in ('local_trials','patch_calls','patch_used','resume','joint_trigger','previous_Guard_same'):
        out[k]=sum(r[k] for r in rows)
    return out

def timing(label,subset,runs):
    ids={z['tag'] for z in subset}
    for trial in ['both',1,2]:
        times=[z for z in runs if z['tag'] in ids and trial in ('both',z['trial'])]
        ex,br,wx,wb,inner=[fsum(z[k]for z in times)for k in
               ('Exact_cpu','Bridge_cpu','Exact_wall','Bridge_wall','Exact_inner')]
        a=[z['Exact_cpu']for z in times]; b=[z['Bridge_cpu']for z in times]
        p95=lambda u:sorted(u)[math.ceil(.95*len(u))-1]
        yield dict(group=label,trial=trial,pairs=len(times),Exact_cpu_s=ex,Bridge_cpu_s=br,
               cpu_saved_pct=delta(ex,br),Exact_avg_s=mean(a),Bridge_avg_s=mean(b),
               Exact_median_s=median(a),Bridge_median_s=median(b),
               Exact_p95_s=p95(a),Bridge_p95_s=p95(b),Exact_max_s=max(a),Bridge_max_s=max(b),
               Exact_slowest=max(times,key=lambda z:z['Exact_cpu'])['tag'],
               Bridge_slowest=max(times,key=lambda z:z['Bridge_cpu'])['tag'],
               Exact_wall_sum_s=wx,Bridge_wall_sum_s=wb,wall_saved_pct=delta(wx,wb),
               Exact_inner_s=inner,saved_vs_inner_pct=delta(inner,br),
               faster_calls=sum(y<x for x,y in zip(a,b)),slower_calls=sum(y>x for x,y in zip(a,b)))

def main():
    rows,times=collect()
    write('paired.csv',rows)
    write('coverage_changes.csv',[r for r in rows if r['outcome'] in ('gain','loss')])
    write('energy_increases.csv',sorted([r for r in rows if r['outcome']=='higher'],key=lambda r:r['saved_pct']))
    write('calls.csv',times)
    quality_rows=[];time_rows=[];effort_rows=[]
    for name,group in groups(rows):
        z=quality(name,group)
        quality_rows.append(z)
        effort_rows.append(effort(name,group))
        time_rows.extend(timing(name,group,times))
        print(name,z['Exact'],z['Bridge'],z['common'],z['lower'],z['equal'],z['higher'],
              'saved pct',round(z['mean_saved_pct'],5),round(z['total_saved_pct'],5),
              'cpu',round(time_rows[-3]['cpu_saved_pct'],3),flush=True)
    for name,group in [('common',[r for r in rows if r['saved_pct'] is not None]),
                       ('same_fail',[r for r in rows if r['outcome']=='neither']),
                       ('gains',[r for r in rows if r['outcome']=='gain'])]:
        if group:time_rows.extend(timing(name,group,times))
    write('quality.csv',quality_rows)
    write('timing.csv',time_rows)
    write('effort.csv',effort_rows)
    print('effort',effort_rows[0])
    print('faster by average',sum(z['cpu_saved_pct']>0 for z in rows))
    print('temperature upper C',[(k,max(r[k+'_upper_C'] or 0 for r in rows))for k in names])
    print('faster by order',[(n,delta(*(sum(r[m+'_cpu']for r in times if r['first']==n)for m in names))) for n in names])
    print('new coverage',Counter((r['series'],r['Exact'],r['patch_used']) for r in rows if r['outcome']=='gain'))
    print('increases: same as prior Both / prior Both at least tied with Exact',Counter(
        (z['prior_Both_hash']==z['Bridge_winner'],z['prior_Both_saved_vs_Exact_pct']>=-EPS)
        for z in rows if z['outcome']=='higher'))
    print('gains also found by prior Both',sum(bool(z['prior_Both_hash'])for z in rows if z['outcome']=='gain'))
    print('audit done',len(rows),len(times))
if __name__=='__main__':main()

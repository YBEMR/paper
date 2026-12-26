"""Paired estimates from the immutable archive. Each input contributes only once."""
from pathlib import Path
import collections, csv, math, sys
from statistics import mean, median
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pack import records
from study import P, d, cases, groups, ARMS, REPS, write
from protocol import rngs
import numpy as np

def read(name):
    with (P/'tables'/name).open() as f:
        return {z['tag']:z for z in csv.DictReader(f)}

def pct(a,b):
    return 100*(b/a-1)

def p95(a):
    return sorted(a)[math.ceil(0.95*len(a))-1]

def mcnemar(gain,loss):
    n=gain+loss
    return min(1.,2*sum(math.comb(n,i) for i in range(min(gain,loss)+1))/2**n)

def summarize():
    evidence=read('feasibility.csv')
    calls, pairs, triggers = [], [], []
    for t, batch in records():
        g=d.series(t)
        by={a:[z for z in batch if z['arm']==a] for a in ARMS}
        pair=dict(tag=t,series=g,requests=evidence[t]['requests'],evidence=evidence[t]['evidence'])
        for z in batch:
            row=z['row']
            k=row['winner']
            calls.append(dict(tag=t,series=g,trial=z['trial']+1,arm=z['arm'],position=row['position'],
                logical_cpu=row['cpu_id'],cpu_s=row['cpu'],wall_s=row['wall'],status=row['status'],
                checks=row['checks'],local_trials=row['local'],paths=len(row['after']),
                retry_cpu_s=row.get('retry_ns',0)/1e9,winner=k,J=z['cert'][k]['J'] if k else '',
                upper_C=z['cert'][k]['upper'] if k else ''))
        for arm in ARMS:
            runs=by[arm]
            a=runs[0]
            q, cert = a['row'],a['cert']
            k=q['winner']
            pair[arm]=q['status']
            pair[arm+'_checks']=q['checks']
            pair[arm+'_paths']=len(q['after'])
            pair[arm+'_J']=cert[k]['J'] if k else None
            pair[arm+'_upper_C']=cert[k]['upper'] if k else None
            for clock in ('cpu','wall'):
                pair[arm+'_'+clock+'_s']=mean(z['row'][clock] for z in runs)
        a,b=(by[v][0]['row'] for v in ARMS)
        win_a,win_b=a['winner'],b['winner']
        outcome=('both' if win_a else 'gained') if win_b else ('lost' if win_a else 'neither')
        log=b.get('retry')
        stage=('move' if log['miss'] is not None else 'fast') if log else ''
        pair.update(outcome=outcome,trigger=int(bool(log)),stage=stage,
            same_winner=int(win_a==win_b) if win_a and win_b else None,
            energy_delta_J=(pair['Retry_J']-pair['Bridge_J']) if win_a and win_b else None,
            cpu_delta_s=pair['Retry_cpu_s']-pair['Bridge_cpu_s'],
            wall_delta_s=pair['Retry_wall_s']-pair['Bridge_wall_s'],
            retry_cpu_s=mean(z['row'].get('retry_ns',0)/1e9 for z in by['Retry']),
            original_patch=int(bool(a['patch'])),original_join=int('join' in a),
            original_join_chosen=a.get('join',{}).get('chosen'),original_resume=int(a['resume']))
        pairs.append(pair)
        if log:
            init=b['initial'][0] if b['initial'] else None
            triggers.append(dict(tag=t,series=g,outcome=outcome,Bridge=a['status'],Retry=b['status'],
                evidence=pair['evidence'],original_checks=a['checks'],before_retry=log['before'],
                raised=log['raised'],reused=int(log['reused']),stage=stage,
                moved_request=log['miss']+1 if log['miss'] is not None else None,
                timed=int(log['timed']),final_checks=b['checks'],seed_J=cert[init]['J'] if init else None,
                seed_upper_C=cert[init]['upper'] if init else None,seed_safe=int(cert[init]['safe']) if init else None,
                winner=win_b,final_J=pair['Retry_J'],final_upper_C=pair['Retry_upper_C'],
                Bridge_cpu_s=pair['Bridge_cpu_s'],Retry_cpu_s=pair['Retry_cpu_s'],
                delta_cpu_s=pair['cpu_delta_s'],retry_cpu_s=pair['retry_cpu_s']))
    assert len(pairs)==250 and len(calls)==2000
    write('paired.csv',pairs)
    write('calls.csv',calls)
    if triggers:
        write('triggers.csv',triggers)
    return pairs,calls

def aggregates(pairs,calls):
    sums,times,rounds=[],[],[]
    for g in ['all',*groups,'trigger','other']:
        if g in ('trigger','other'):
            sub=[p for p in pairs if p['trigger']==int(g=='trigger')]
        else:
            sub=[p for p in pairs if g=='all' or p['series']==g]
        n=len(sub)
        if not n:
            continue
        ids={q['tag'] for q in sub}
        common=[p for p in sub if p['outcome']=='both']
        c=collections.Counter(p['outcome'] for p in sub)
        a,b=c['both']+c['lost'],c['both']+c['gained']
        entry=dict(series=g,n=n,Bridge=a,Retry=b,Bridge_pct=100*a/n,Retry_pct=100*b/n,
            gain_pp=100*(b-a)/n,gained=c['gained'],lost=c['lost'],common=c['both'],neither=c['neither'],
            same_winner=sum(p['same_winner'] for p in common),triggered=sum(p['trigger'] for p in sub),
            fast_gains=sum(p['outcome']=='gained' and p['stage']=='fast' for p in sub),
            move_attempts=sum(p['stage']=='move' for p in sub),
            move_gains=sum(p['outcome']=='gained' and p['stage']=='move' for p in sub),
            infeasible=sum(p['evidence'].startswith('infeasible') for p in sub),
            unknown=sum(p['evidence']=='unknown' for p in sub),
            mcnemar_exact_two_sided=mcnemar(c['gained'],c['lost']) if g=='all' else None)
        for v in ARMS:
            entry[v+'_common_J']=mean(q[v+'_J'] for q in common) if common else None
            entry[v+'_checks']=sum(q[v+'_checks'] for q in sub)
            entry[v+'_max_checks']=max(q[v+'_checks'] for q in sub)
            entry[v+'_paths']=sum(q[v+'_paths'] for q in sub)
        entry['max_abs_delta_common_J']=max((abs(q['energy_delta_J']) for q in common),default=None)
        sums.append(entry)
        tm=dict(series=g,n=n,retry_s_per_input=mean(q['retry_cpu_s'] for q in sub))
        for clock in ('cpu','wall'):
            a,b=[[q[arm+'_'+clock+'_s'] for q in sub] for arm in ARMS]
            tm.update({clock+'_Bridge_s':mean(a),clock+'_Retry_s':mean(b),
                       clock+'_delta_s':mean(b)-mean(a),clock+'_delta_pct':pct(mean(a),mean(b)),
                       clock+'_Bridge_median_s':median(a),clock+'_Retry_median_s':median(b),
                       clock+'_Bridge_p95_s':p95(a),clock+'_Retry_p95_s':p95(b)})
        times.append(tm)
        for r in REPS:
            both=[[q for q in calls if q['tag'] in ids and q['trial']==r+1 and q['arm']==arm] for arm in ARMS]
            assert all(len(x)==n for x in both)
            if g in groups:
                assert all(sum(q['position']==1 for q in x)==25 for x in both)
            a,b=[mean(q['cpu_s'] for q in arm) for arm in both]
            wa,wb=[mean(q['wall_s'] for q in arm) for arm in both]
            rounds.append(dict(series=g,trial=r+1,Bridge_cpu_s=a,Retry_cpu_s=b,cpu_delta_pct=pct(a,b),
                Bridge_wall_s=wa,Retry_wall_s=wb,wall_delta_pct=pct(wa,wb),
                retry_s_per_input=mean(q['retry_cpu_s'] for q in both[1])))
    write('summary.csv',sums)
    write('timing.csv',times)
    write('rounds.csv',rounds)
    print(sums[0],times[0])

def intervals(pairs):
    """Descriptive paired percentile intervals preserving five group sizes."""
    rng=rngs()[7]
    trials=10000
    # Each bootstrap row contains paired input indices, never separate timings.
    indices=[]
    for g in groups:
        ids=[i for i,p in enumerate(pairs) if p['series']==g]
        assert len(ids)==50
        indices.append(rng.choice(ids,size=(trials,len(ids)),replace=True))
    idx=np.concatenate(indices,axis=1)
    assert idx.shape==(trials,250)
    def paired(values):
        x=np.asarray(values,dtype=float)
        return np.r_[x.mean(),x[idx].mean(axis=1)]
    results=[]
    def add(metric, values):
        sample=values[1:]
        sample=sample[np.isfinite(sample)]
        low,high=np.percentile(sample,[2.5,97.5]) if len(sample) else (None,None)
        results.append(dict(metric=metric,estimate=values[0],p025=low,p975=high,
                            repetitions=trials,defined=len(sample)))
    add('success_delta_pp',100*paired([int(p['Retry']=='ok')-int(p['Bridge']=='ok') for p in pairs]))
    add('trigger_pct',100*paired([p['trigger'] for p in pairs]))
    denom=paired([p['outcome']=='both' for p in pairs])
    with np.errstate(invalid='ignore',divide='ignore'):
        add('mean_energy_delta_common_J',paired([p['energy_delta_J'] or 0 for p in pairs])/denom)
    for clock in ('cpu','wall'):
        a,b=[paired([p[arm+'_'+clock+'_s'] for p in pairs]) for arm in ARMS]
        add(clock+'_delta_s',b-a)
        add(clock+'_delta_pct',pct(a,b))
    write('intervals.csv',results)

if __name__=='__main__':
    pairs,calls=summarize()
    aggregates(pairs,calls)
    intervals(pairs)

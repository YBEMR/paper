"""Generate paired tables from the full archives. No solver imports."""
import sys, math, csv, json, collections
from pathlib import Path
from statistics import mean, median
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import records
from study import d, P, C, REPS, ARMS, order, groups, cases, indexed, write

def rows(f):
    with (P/'tables'/f).open() as inp:
        return {r['tag']:r for r in csv.DictReader(inp)}

def pct(a, b):
    return 100*(b/a - 1)

def p95(seq):
    return sorted(seq)[math.ceil(0.95*len(seq))-1]

def main():
    ref = indexed('paired.csv')
    diag = rows('diagnosis.csv')
    evidence = rows('feasibility.csv')
    paths = json.loads((P/'raw'/'first_paths.json').read_text())
    calls, pairs, recovered = [], [], []
    for t, batch in records():
        g = d.series(t)
        by = {a:[z for z in batch if z['arm']==a] for a in ARMS}
        for z in batch:
            row = z['row']
            win = row['winner']
            calls.append(dict(tag=t, series=g, arm=z['arm'], trial=z['trial']+1,
                position=row['position'], logical_cpu=row['cpu_id'], status=row['status'],
                checks=row['checks'], local_trials=row['local'], paths=len(row['after']),
                retry=int('retry' in row), retry_cpu_s=row.get('retry_ns',0)/1e9,
                cpu_s=row['cpu'], wall_s=row['wall'], winner=win, J=z['cert'][win]['J'] if win else '',
                upper_C=z['cert'][win]['upper'] if win else ''))
        pair = dict(tag=t, series=g, previous=ref[t]['classification'], evidence=evidence[t]['evidence'])
        for arm in ARMS:
            runs = by[arm]
            row, cert = runs[0]['row'], runs[0]['cert']
            win = row['winner']
            pair[arm] = row['status']
            pair[arm+'_checks'] = row['checks']
            pair[arm+'_paths'] = len(row['after'])
            pair[arm+'_J'] = cert[win]['J'] if win else None
            pair[arm+'_upper_C'] = cert[win]['upper'] if win else None
            for clock in ('cpu','wall'):
                pair[arm+'_'+clock+'_s'] = mean(z['row'][clock] for z in runs)
        pair.update(retry=int('retry' in row), retry_cpu_s=mean(
            z['row'].get('retry_ns',0)/1e9 for z in by['Retry']),
            delta_cpu_s=pair['Retry_cpu_s']-pair['Bridge_cpu_s'],
            same_winner=int(by['Bridge'][0]['row']['winner']==win) if pair['Bridge']=='ok' else None)
        assert (win or '') == evidence[t]['winner']
        if win:
            assert abs(pair['Retry_J']-float(evidence[t]['J'])) < 1e-6
        if pair['retry']:
            q = diag[t]
            init, = row['initial']
            opt, = row['after']
            log = row['retry']
            assert paths[t]['jobs'] == row['jobs'] and init == paths[t]['initial']
            assert [r[0] for r in runs[0]['plans'][init]] == paths[t]['repaired_modes']
            assert win in (opt,init) and log['timed'] and int(q['checks']) == pair['Bridge_checks']
            assert int(q['repaired_prefix']) == len(paths[t]['modes'])
            changed = [i+1 for i,(a,b) in enumerate(zip(paths[t]['modes'],paths[t]['repaired_modes']))
                       if (a>=8) != (b>=8)]
            assert changed == ([int(q['migrated_request'])] if q['migrated_request'] else [])
            assert log['miss'] == (changed[0]-1 if changed else None)
            peer = [float(ref[t][a+'_J']) for a in ['Zhou','Li','CAuWS','Yao-GE'] if ref[t][a+'_J']]
            recovered.append(dict(tag=t, previous=ref[t]['classification'], device=q['device'],
                scene=q['scene'], within=q['within'], first_miss=q['first_miss'], late_ms=q['late_ms'],
                old_checks=pair['Bridge_checks'], before_retry=log['before'], raised=log['raised'],
                reuse=int(log['reused']), migrated_request=q['migrated_request'], final_checks=row['checks'],
                seed_J=cert[init]['J'], seed_upper_C=cert[init]['upper'], final_J=cert[win]['J'],
                saved_from_seed_pct=-pct(cert[init]['J'],cert[win]['J']),
                final_peak_C=cert[win]['peak'], final_upper_C=cert[win]['upper'],
                min_previous_peer_J=min(peer) if peer else None, Bridge_cpu_s=pair['Bridge_cpu_s'],
                Retry_cpu_s=pair['Retry_cpu_s'], retry_cpu_s=pair['retry_cpu_s'],
                delta_cpu_s=pair['delta_cpu_s'], winner=win))
        pairs.append(pair)
    assert set(diag)==set(paths)=={q['tag'] for q in recovered}
    assert len(pairs)==250 and len(calls)==2000
    write('paired.csv',pairs)
    write('recovered.csv',recovered)
    write('calls.csv',calls)
    sums, times, repeat, peer_results = [], [], [], []
    for g in ['all'] + groups + ['trigger','other']:
        def include(p):
            if g in ('trigger','other'):
                return (p['tag'] in diag)==(g=='trigger')
            return g=='all' or p['series']==g
        sub = [p for p in pairs if include(p)]
        n = len(sub)
        sa = {p['tag'] for p in sub if p['Bridge']=='ok'}
        sb = {p['tag'] for p in sub if p['Retry']=='ok'}
        both = [p for p in sub if p['tag'] in sa & sb]
        s = dict(series=g, n=n, Bridge=len(sa), Retry=len(sb), Bridge_pct=100*len(sa)/n,
            Retry_pct=100*len(sb)/n, gain_pp=100*(len(sb)-len(sa))/n,
            gained=len(sb-sa), lost=len(sa-sb), common=len(both),
            same_winner=sum(p['same_winner'] for p in both), triggered=sum(p['retry'] for p in sub),
            infeasible=sum(p['evidence']=='infeasible_relaxed' for p in sub),
            unknown=sum(p['evidence']=='unknown' for p in sub))
        for arm in ARMS:
            s[arm+'_common_J']=mean(p[arm+'_J'] for p in both) if both else None
            s[arm+'_checks']=sum(p[arm+'_checks'] for p in sub)
            s[arm+'_max_checks']=max(p[arm+'_checks'] for p in sub)
            s[arm+'_paths']=sum(p[arm+'_paths'] for p in sub)
        sums.append(s)
        tm = dict(series=g,n=n,retry_s_per_input=mean(p['retry_cpu_s'] for p in sub))
        for clock in ('cpu','wall'):
            a, b = [[p[arm+'_'+clock+'_s'] for p in sub] for arm in ARMS]
            tm.update({clock+'_Bridge_s':mean(a), clock+'_Retry_s':mean(b),
                       clock+'_delta_s':mean(b)-mean(a),clock+'_delta_pct':pct(mean(a),mean(b)),
                       clock+'_Bridge_median_s':median(a),clock+'_Retry_median_s':median(b),
                       clock+'_Bridge_p95_s':p95(a),clock+'_Retry_p95_s':p95(b)})
        times.append(tm)
        for r in REPS:
            ar = [[q for q in calls if include(q) and q['arm']==arm and q['trial']==r+1] for arm in ARMS]
            assert all(len(x)==n for x in ar)
            if g in groups:
                assert all(sum(q['position']==1 for q in x)==25 for x in ar)
            a, b = [mean(q['cpu_s'] for q in x) for x in ar]
            repeat.append(dict(series=g,trial=r+1,Bridge_s=a,Retry_s=b,delta_pct=pct(a,b),
                retry_s_per_input=mean(q['retry_cpu_s'] for q in ar[1])))
        if g not in ('all','trigger','L8_128_35','C2_160_35'):
            continue
        for name in ['Zhou','Li','CAuWS','Yao-GE']:
            base = [p for p in sub if ref[p['tag']][name+'_J']]
            same = [p for p in base if p['Retry']=='ok']
            diff = [-pct(float(ref[p['tag']][name+'_J']),p['Retry_J']) for p in same]
            peer_results.append(dict(series=g,peer=name,n=n,Retry_solved=len(sb),peer_solved=len(base),
                common=len(same),mean_pair_saving_pct=mean(diff) if diff else None,
                lower=sum(x>1e-6 for x in diff),tie=sum(abs(x)<=1e-6 for x in diff),
                higher=sum(x< -1e-6 for x in diff)))
    write('summary.csv',sums)
    write('timing.csv',times)
    write('rounds.csv',repeat)
    write('prior_peers.csv',peer_results)
    print('PASS',sums[0],times[0])

if __name__ == '__main__':
    main()

"""Rebuild aggregate timing, controls and per-trigger energy data from verified outputs."""
from pathlib import Path
import sys
from statistics import mean,median
from collections import Counter
from math import fsum
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study_io import b,grid,groups,records,ROUNDS
from audit import rv,np

def main():
    index={z['tag']:z for z in b.read_csv(b.T/'grid.csv')}
    trigger={z['tag']:z for z in b.read_csv(b.T/'trigger29.csv')}
    stats=[]; costs=[]; tuning=[]
    for dest,_,tags in groups():
        for t,q in zip(tags,records(dest),strict=True):
            r=index[t]; g=q['arms']['Guard']; a=q['arms']['Bridge']
            assert (t in trigger)==(g['status']=='timing')
            for i,pair in enumerate(q['times'],1):
                costs.append(dict(tag=t,trial=i,first=next(iter(pair)),guard_s=pair['Guard']['cpu'],
                    bridge_s=pair['Bridge']['cpu'],extra_s=pair['Bridge']['extra_ns']/1e9,
                    triggered=t in trigger,success=a['status']=='ok',new=t in trigger and bool(a['winner'])))
            if t not in trigger or not a['winner']:continue
            initial=a['initial'][0]; chosen=a['winner']
            base=q['cert'][initial]
            best=q['cert'][chosen]
            j,H=rv.calendar(grid[t])
            p=np.asarray(q['plans'][chosen])
            diff=j[:,2]-p[:,2]-2
            assert min(diff)>=0
            assert base['safe'] and best['safe'] and best['J']<=base['J']+1e-7
            tuning.append(dict(tag=t,source=r['old_source'],operation=r['operation'],start_J=base['J'],
                          start_upper_C=base['upper'],winner_J=best['J'],winner_upper_C=best['upper'],
                          min_slack_ticks=min(diff),tight_jobs=int(sum(diff==0)),
                          saving_pct=100*(1-best['J']/base['J']),initial=initial,winner=chosen))
    for label,sub in [('all',costs),('trigger',[r for r in costs if r['triggered']]),
                      ('recovered',[r for r in costs if r['new']]),
                      ('untriggered',[r for r in costs if not r['triggered']])]:
        for i in [*range(1,ROUNDS+1),'total']:
            rows=[z for z in sub if i=='total' or z['trial']==i]
            g=fsum(z['guard_s'] for z in rows)
            a=fsum(z['bridge_s'] for z in rows)
            extra=fsum(z['extra_s'] for z in rows)
            stats.append(dict(scope=label,trial=i,calls_per_arm=len(rows),guard_s=g,bridge_s=a,
                              cpu_increase_pct=100*(a/g-1),extra_s=extra,extra_pct_of_guard=100*extra/g,
                              extra_mean_ms=1e3*extra/len(rows),
                              extra_median_ms=1e3*median(z['extra_s'] for z in rows),
                              extra_max_ms=1e3*max(z['extra_s'] for z in rows)))
    b.write('timing.csv',stats)
    b.write('tuning.csv',tuning)
    r=list(index.values())
    print('grid',Counter(z['outcome']for z in r))
    print('counts',{f:sum(int(z[f]) for z in r)for f in ('guard_checks','bridge_checks','guard_paths','bridge_paths')})
    print('max extra checks',max(int(z['extra_checks']) for z in r))
    print('max checks',max(int(z['bridge_checks']) for z in r))
    print('max certified upper',max((float(z['upper_C']),z['tag']) for z in r if z['winner']))
    new=[z for z in tuning if z['source']=='witness_only']
    print('recovered',Counter(z['operation'] for z in new))
    print('certified upper on 21',max((z['winner_upper_C'],z['tag']) for z in new))
    print('tuning savings on 21 vs starts',mean(v['saving_pct']for v in new),
          min(v['saving_pct']for v in new),max(v['saving_pct']for v in new))
    print('tight final plans on 21',sum(v['min_slack_ticks']==0 for v in new))
    print('counterfactuals, timing only')
    controls=b.read_csv(b.T/'controls.csv')
    def passes(t,swaps,moves,clock):
        return any(v['tag']==t and v['timing_ok']=='1' and v['clocks']==('bridge' if clock else 'local')
                   and (v['operation']=='clock' or (swaps and v['operation'].startswith('swap'))
                   or (moves and v['operation'].startswith('move'))) for v in controls)
    compare=[]
    for swaps,moves,clock in [(1,0,0),(0,1,0),(1,1,0),(0,0,1),(1,0,1),(0,1,1),(1,1,1)]:
        ok=[t for t in trigger if passes(t,swaps,moves,clock)]
        counts=Counter(index[t]['old_source'] for t in ok)
        row=dict(swap=swaps,move=moves,clock_bridge=clock,old_swaps=counts['swap'],
                 old_misses=counts['witness_only'],relaxed_infeasible=counts['infeasible_relaxed'],
                 all_timed=len(ok),missed_feasible='|'.join(t for t in trigger if t not in ok and index[t]['relaxed']=='1'))
        compare.append(row)
        print(list(row.values())[:-1])
    b.write('ablation.csv',compare)
    assert all(int(r['same_hash'])==1 for r in index.values() if r['old_source'] in ('Guard','swap'))
    assert len(tuning)==27 and len(new)==21 and not any(z['outcome']=='unknown' for z in r)
    assert set(ok)=={z['tag'] for z in tuning}


def check_profile():
    rows=b.read_csv(b.T/'profile.csv')
    old={r['tag']:r for r in b.read_csv(b.T/'trigger29.csv')}
    assert len(rows)==ROUNDS*len(old)
    assert {(r['tag'],int(r['trial'])) for r in rows}=={(t,i+1) for t in old for i in range(ROUNDS)}
    for r in rows:
        assert r['operation']==old[r['tag']]['op'] and bool(int(r['success']))==bool(r['operation'])
        scan,through,tune,other,total=(float(r[f+'_ms']) for f in ('search','through_initial','compact','other','total'))
        assert 0<scan<=through<=total and tune>=0 and other>=0
        assert abs(through+tune+other-total)<1e-6
    ok=[r for r in rows if int(r['success'])]
    print('supplementary mean ms per success',{f:mean(float(r[f]) for r in ok) for f in ok[0] if f.endswith('_ms')})

if __name__=='__main__':
    main()
    check_profile()

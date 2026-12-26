"""Validate every archived solution without importing either scheduler."""
from pathlib import Path
import sys, json, csv, collections
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import records
from study import P, C, d, cases, kdim, write, ARMS, REPS
from audit250 import auditor
from verify5 import summary, base, rv
assert not {'joiner','worker','repair','solver','standalone'}.intersection(sys.modules)
assert not set(cases).intersection(base.v.cases)
base.v.cases.update(cases)

def run():
    cache, stamps, labels = {}, collections.defaultdict(set), []
    previous = {q['jobs'] for q in csv.DictReader((C/'tables'/'feasibility.csv').read_text().splitlines())}
    new = set()
    count = 0
    for t,batch in records():
        c, key, j, H, pk, up, inlet, cl, ini = base.data(t)
        jobs = rv.digest(j)
        assert jobs not in previous and jobs not in new
        new.add(jobs)
        seen = {}
        proof = set()
        for z in batch:
            arm, row = z['arm'], z['row']
            # Both share the Bridge calendar, proof format, objective and constraints.
            reason, ok = base.check(t, auditor.normalize(dict(z,arm='Bridge')), cache)
            if reason:
                proof.add(reason)
            assert row['jobs']==jobs and row['cpu']>0 and row['wall']>0
            assert ok==bool(row['winner'])
            static = {k:v for k,v in row.items()
                      if k not in ('cpu','wall','position','extra_ns','retry_ns')}
            stable = (static,z['plans'],z['cert'])
            assert seen.setdefault(arm,stable)==stable
            for h in z['cert']:
                stamps[t,h].add(arm)
            if 'retry' in row:
                u = row['retry']
                assert arm=='Retry' and u['before']<=382 and row['retry_ns']>0
                assert 0<=u['raised']<=len(j) and u['reused']==(u['raised']==0)
                assert row['checks']==u['before']+(not u['reused'])+(u['miss'] is not None)
                assert len(row['initial'])==int(u['timed'])
                if u['miss'] is not None:
                    assert 0<=u['miss']<len(j)
                if u['timed']:
                    p = z['plans'][row['initial'][0]]
                    assert len(p)==len(j) and all(x[0] in (7,11) for x in p)
            count += 1
        a,b = (seen[v][0] for v in ARMS)
        if 'retry' not in b:
            assert seen['Retry']==seen['Bridge']
        else:
            assert a['menu_hash']==b['menu_hash']
            assert a['checks']>=b['retry']['before']
            if a['status']!='timing':
                assert a['checks']>382
        lo, step = summary.relaxed(c) if kdim(t)==2 else ('','')
        win = b['winner'] or a['winner']
        assert not (win and (lo==0 or proof))
        label = 'feasible' if win else 'infeasible_relaxed' if lo==0 else 'infeasible_proof' if proof else 'unknown'
        labels.append(dict(tag=t,series=d.series(t),jobs=jobs,requests=len(j),horizon_ticks=H,
                           history_peak_C=pk,history_upper_C=up,inlet_C=inlet,relaxed=lo,last_step=step,
                           proofs='|'.join(sorted(proof)),Bridge=a['status'],Retry=b['status'],
                           evidence=label,witness=win,J=cache[t,win]['J'] if win else '',
                           upper_C=cache[t,win]['upper_C'] if win else ''))
        if len(labels)%50==0:
            print('checked',len(labels),len(cache),flush=True)
    assert {r['tag'] for r in labels}==set(cases) and count==len(cases)*len(ARMS)*len(REPS)
    for k,q in cache.items():
        q['methods']='|'.join(sorted(stamps[k]))
    write('certificates.csv',[cache[k] for k in sorted(cache)])
    write('feasibility.csv', sorted(labels,key=lambda r:r['tag']))
    print('PASS', count, 'calls,',len(cache),'schedules, max J error',max(q['error_J'] for q in cache.values()),
          collections.Counter(r['evidence'] for r in labels))

if __name__=='__main__':
    run()

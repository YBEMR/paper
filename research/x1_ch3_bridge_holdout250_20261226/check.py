"""Recount outcomes directly from raw runs. Inventory existing branches only."""
import csv, json, lzma, collections, math, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import P, R, cases, ARMS, write
from protocol import sha

def table(name):
    with (P/'tables'/(name+'.csv')).open() as f:
        return list(csv.DictReader(f))

def archive(folder):
    for f in sorted((folder/'raw').glob('*.jsonl.xz')):
        with lzma.open(f,'rt') as source:
            for line in source:
                yield json.loads(line)

def recount():
    clocks=collections.Counter()
    solved={a:{} for a in ARMS}
    ids=set()
    triggers=set()
    counts=collections.Counter()
    for batch in archive(P):
        t=batch[0]['tag']
        assert t not in ids and t in cases
        ids.add(t)
        assert {q['tag'] for q in batch}=={t} and len(batch)==8
        assert len({q['row']['cpu_id'] for q in batch})==1
        for q in batch:
            name=q['arm']
            row=q['row']
            counts[t,name]+=1
            for key in ['cpu','wall','checks']:
                clocks[name,key]+=row[key]
            if 'retry' in row:
                assert name=='Retry'
                r=row['retry']
                triggers.add(t)
                assert r['timed'] and r['miss'] is None and not r['reused']
                clocks['Retry','branch']+=row['retry_ns']/1e9
                init,=row['initial']
                assert row['after']==[row['winner']]
                assert q['cert'][init]['mapping']==q['cert'][row['winner']]['mapping']
            w=row['winner']
            if w:
                value=(w,q['cert'][w]['J'])
                assert solved[name].setdefault(t,value)==value
    assert len(counts)==500 and set(counts.values())=={4} and ids==set(cases)
    a,b=(solved[k] for k in ARMS)
    assert len(a)==183 and len(b)==185 and a.items()<=b.items()
    assert set(b)-set(a)==triggers=={'C2_160_35_H04','L8_128_35_H40'}
    tim=table('timing')[0]
    sums=table('summary')[0]
    assert math.isclose(float(sums['gain_pp']),100*(len(b)-len(a))/len(cases))
    assert float(sums['mcnemar_exact_two_sided'])==2/(2**len(triggers))
    for name in ARMS:
        assert int(sums[name])==len(solved[name])
        assert math.isclose(float(sums[name+'_common_J']),sum(solved[name][t][1] for t in a)/len(a))
        assert int(sums[name+'_checks'])*4==clocks[name,'checks']
        for clock in ('cpu','wall'):
            assert math.isclose(clocks[name,clock]/1000,float(tim[clock+'_'+name+'_s']))
    assert math.isclose(clocks['Retry','branch']/1000,float(tim['retry_s_per_input']))
    labels={q['tag']:q['evidence'] for q in table('feasibility')}
    assert set(labels)==ids and {t for t in ids if labels[t]=='infeasible_relaxed'}==ids-set(b)
    assert {t for t in ids if labels[t]=='feasible'}==set(b)
    assert len(table('certificates'))==720 and len(table('calls'))==2000
    print('PASS published results')

def inventory():
    # Secondary descriptive counts from the unmodified repair implementation.
    manifest={s.split('  ')[1]:s.split('  ')[0] for s in (R/'SHA256SUMS').read_text().splitlines()}
    paths={k for k in manifest if k.startswith('raw/') and k.endswith('.jsonl.xz')}
    assert paths=={str(p.relative_to(R)) for p in (R/'raw').glob('*.jsonl.xz')}
    assert all(sha(R/k)==manifest[k] for k in paths)
    results=[]
    for name,folder in [('development',R),('holdout',P)]:
        rows=[]
        for batch in archive(folder):
            z,=[q for q in batch if q['arm']=='Retry' and q['trial']==0]
            rows.append(z['row'])
        assert len(rows)==250
        for branch, entered, completed in [
            ('empty_menu', lambda r:bool(r['patch']), lambda r:any(p['chosen'] is not None for p in r['patch'])),
            ('boundary',lambda r:'join' in r,lambda r:bool(r['join']['chosen'])),
            ('resume',lambda r:r['resume'],lambda r:len(r['after'])>2),
            ('fast_replay',lambda r:'retry' in r and not r['retry']['reused'],
             lambda r:r['retry']['miss'] is None and r['retry']['timed']),
            ('single_move',lambda r:'retry' in r and r['retry']['miss'] is not None,lambda r:r['retry']['timed'])]:
            sub=[r for r in rows if entered(r)]
            passed=[r for r in sub if completed(r)]
            results.append(dict(dataset=name,n=len(rows),branch=branch,entered=len(sub),
                                completed_step=len(passed),completed_and_solved=sum(bool(q['winner']) for q in passed)))
    write('branches.csv',results)

if __name__=='__main__':
    recount()
    inventory()

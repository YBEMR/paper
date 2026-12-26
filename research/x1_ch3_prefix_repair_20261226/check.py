"""Study-specific regression checks. Run after the published tables are rebuilt."""
from pathlib import Path
import csv, math, json, lzma, collections
P = Path(__file__).resolve().parent

def table(name):
    with (P/'tables'/(name+'.csv')).open() as f:
        return list(csv.DictReader(f))

counts = collections.Counter()
times = collections.Counter()
wins = collections.defaultdict(list)
lookup = {q['tag']:q for q in table('paired')}
diagnosis = {q['tag']:q for q in table('diagnosis')}
prefix = json.loads((P/'raw'/'first_paths.json').read_text())
for path in sorted((P/'raw').glob('*.jsonl.xz')):
    with lzma.open(path, 'rt') as f:
        for line in f:
            seq = json.loads(line)
            t = seq[0]['tag']
            assert len(seq)==8 and len({q['row']['cpu_id'] for q in seq})==1
            for run in seq:
                r = run['row']
                name = run['arm']
                counts[t,name] += 1
                times[name,'cpu'] += r['cpu']
                times[name,'wall'] += r['wall']
                times[name,'checks'] += r['checks']
                times[name,'retry'] += r.get('retry_ns',0)/1e9
                assert lookup[t][name] == r['status']
                if not r['winner']:
                    continue
                w = r['winner']
                wins[t,name].append((w,r['jobs'],run['cert'][w]['J']))
                if t in prefix:
                    modes = prefix[t]['modes']
                    init = r['initial'][0]
                    p = run['plans'][init]
                    assert r['after'] == [w] and len(modes) == len(p)
                    assert [a[0] for a in p] == prefix[t]['repaired_modes']
                    moved = [i+1 for i, (a, b) in enumerate(zip(modes, p)) if (a<8) != (b[0]<8)]
                    assert moved == ([int(diagnosis[t]['first_miss'])] if r['retry']['miss'] is not None else [])
                    assert all(q[0] in (7,11) for q in p)
                    assert run['cert'][w]['upper'] <= 80

assert len(counts)==500 and set(counts.values())=={4}
solved = {}
for name in ('Bridge','Retry'):
    solved[name] = {t for t,a in wins if a==name}
    for t in solved[name]:
        assert len(wins[t,name])==4 and len(set(wins[t,name]))==1
assert len(solved['Bridge'])==182 and len(solved['Retry'])==188
assert solved['Bridge'] < solved['Retry']
assert solved['Retry']-solved['Bridge']==set(prefix)==set(diagnosis)
for t in solved['Bridge']:
    assert wins[t,'Bridge']==wins[t,'Retry']
for name in ('Bridge','Retry'):
    s = table('summary')[0]
    assert len(solved[name])==int(s[name])
    assert math.isclose(sum(wins[t,name][0][2] for t in solved['Bridge'])/182, float(s[name+'_common_J']))
    assert times[name,'checks']==4*int(s[name+'_checks'])
    for clock in ('cpu','wall'):
        assert math.isclose(times[name,clock]/1000, float(table('timing')[0][clock+'_'+name+'_s']))
assert math.isclose(times['Retry','retry']/1000, float(table('timing')[0]['retry_s_per_input']))
miss = table('misses')
assert len(miss)==1545 and sum(r['device']=='DLA' and r['tag'].startswith('L8') for r in miss)==1250
for t, q in diagnosis.items():
    ids = [r for r in miss if r['tag']==t]
    assert len(ids)==int(q['checks']) and ids[0]['request']==q['first_miss']
    assert ids[0]['late_ms']==q['late_ms']
    assert int(q['isolated_timed'])==1
assert collections.Counter(r['evidence'] for r in table('feasibility')) == dict(
    feasible=188, infeasible_relaxed=62)
assert len(table('calls'))==2000 and len(table('certificates'))==720
print('PASS published findings')

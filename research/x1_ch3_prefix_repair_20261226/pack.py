"""Store the complete per-call data, including identical repeats, in original order."""
import json, sys, lzma, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import d, W, P, cases, groups, REPS, order, kdim

def parts():
    for g in groups:
        step = 10 if g.startswith('L8') else 25
        tags = sorted(t for t in cases if d.series(t) == g)
        for i in range(0, 50, step):
            yield P/'raw'/f'{g}_{i+1:02d}.jsonl.xz', tags[i:i+step]

def load(t):
    return [d.load(t, r, a) for r in REPS for a in order(t, r)]

def records():
    for path, tags in parts():
        with lzma.open(path, 'rt') as inp:
            for t, line in zip(tags, inp, strict=True):
                runs = json.loads(line)
                assert [(z['tag'], z['trial'], z['arm'], z['row']['position']) for z in runs] == [
                    (t, r, a, p) for r in REPS for p, a in enumerate(order(t, r), 1)]
                assert len(set(z['row']['cpu_id'] for z in runs)) == 1
                yield t, runs

if __name__ == '__main__':
    assert (W/'run.sha256').read_bytes() == (P/'design.sha256').read_bytes()
    events = collections.Counter()
    for path in W.glob('worker-*.log'):
        cpu = int(path.stem.split('-')[1])
        for line in path.read_text().splitlines():
            if line.startswith('done '):
                t = line.split()[1]
                assert cpu == int((W/('cpu-'+t)).read_text())
                assert kdim(t) in (2, 4)
                events[t] += 1
    assert events == dict.fromkeys(cases, 1)
    (P/'raw').mkdir(exist_ok=True)
    for path, tags in parts():
        with lzma.open(path, 'xt', preset=4) as out:
            for t in tags:
                out.write(json.dumps(load(t), allow_nan=False, separators=(',', ':'))+'\n')
    for t, runs in records():
        assert runs == load(t) and runs[0]['row']['cpu_id'] == int((W/('cpu-'+t)).read_text())
    print('PASS archive', len(events))

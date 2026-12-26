"""Pinned upstream solvers and a deterministic, outcome-blind holdout design."""
from pathlib import Path
import os, sys, json, csv, hashlib, itertools, collections
P = Path(__file__).resolve().parent
C = Path(os.environ['CORE250'])
R = Path(os.environ['REPAIR250'])
BASE = '2a9fc3ab2b8f8954c90dc639d0cbeccd8f36b8c8'
SEED = int(BASE[:16], 16)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for folder, digest in [
    (C, '399c8cf987ffdf2985260e6b5d395c8db23100952ef9920f0ead1f8662f7dc93'),
    (R, 'fc64b4d21653c6e7413091341611fbd541d6d7b81b6c01f99737ef9bf8b0cf86')]:
    assert sha(folder/'SHA256SUMS') == digest
    for line in (folder/'SHA256SUMS').read_text().splitlines():
        h, name = line.split('  ')
        if name.endswith(('.sh','.py','.json')) and not name.startswith('raw/'):
            assert sha(folder/name) == h, name
sys.path.insert(0, str(C))
import core
from core import d, W, groups, kdim, rates, project
assert sha(R/'repair.py') == 'b3545390e614c9275dd9c54097265aa80b00deb1db0477573506f1e9f8b8a772'
assert sha(d.B/'joiner.py') == 'de504bf50cf998c924206d0638b29ac83fbbdf08ee67b6825fb2827d0a88b8a0'

def history():
    old = core.history()
    dev = {(tuple(a),tuple(b)) for c in core.cases.values()
           for a,b in zip(c['counts'],c['counts'][1:])}
    assert (len(old),len(dev),len(old|dev)) == (3110,426,3536)
    return old | dev

def rngs():
    import numpy as np
    assert np.__version__ == '1.26.4'
    return [np.random.Generator(np.random.PCG64(s)) for s in np.random.SeedSequence(SEED).spawn(8)]

def write(name, rows):
    rows = list(rows)
    assert rows
    out = P/'tables'/name
    out.parent.mkdir(exist_ok=True)
    with out.open('w', newline='') as f:
        dst = csv.DictWriter(f, list(rows[0]), lineterminator='\n')
        dst.writeheader()
        dst.writerows(rows)

def generate():
    rng = rngs()
    old, used, cases, base, rejections = history(), set(), {}, {}, {}
    grids = {2: [(x,128-x) for x in range(39,90)],
             4: [(*x,128-sum(x)) for x in itertools.product(range(13,52),repeat=3)
                 if 13<=128-sum(x)<=51]}
    for index,g in enumerate(groups):
        _, rate, dl = g.split('_')
        k = kdim(g+'_H01')
        grid = grids[k]
        def choose(stream):
            return grid[int(stream.integers(len(grid)))]
        reject = collections.Counter()
        for i in range(1,51):
            t = f'{g}_H{i:02d}'
            while True:
                a,b = choose(rng[index]),choose(rng[index])
                ps = {r:(project(a,r),project(b,r)) for r in rates}
                if any(x==y for x,y in ps.values()):
                    reject['constant']+=1
                elif any(pair in used for pair in ps.values()):
                    reject['duplicate']+=1
                elif any(ps[r] in old for r in (128,160)):
                    reject['historical']+=1
                else:
                    break
            used.update(ps.values())
            base[t] = ps
            seq = list(ps[int(rate)])
            if g.startswith('L8_'):
                while len(seq)<8:
                    z = choose(rng[5])
                    p = seq[-1],z
                    if z==seq[-1] or p in old or p in used:
                        reject['suffix']+=1
                        continue
                    used.add(p)
                    seq.append(z)
            cases[t] = dict(core.v.cases[f'N{k}_120_35_01'],counts=seq,id=t,deadline_ms=int(dl))
        rejections[g]=dict(reject)
    work={2:[],4:[]}
    for g in [groups[-1], *groups[:-1]]:
        tags = sorted(t for t in cases if d.series(t)==g)
        rng[6].shuffle(tags)
        work[kdim(tags[0])].extend(tags)
    meta=dict(commit=BASE,seed_hex=BASE[:16],seed=SEED,historical_pairs=len(old),
              pools={k:len(g) for k,g in grids.items()},reject=rejections,projections=base)
    for name,obj in [('cases.json',cases),('sampling.json',meta),('sequence.json',work)]:
        (P/name).write_text(json.dumps(obj,separators=(',',':'),sort_keys=True)+'\n')
    print('Frozen design',len(cases),SEED,rejections)

if __name__=='__main__':
    generate()

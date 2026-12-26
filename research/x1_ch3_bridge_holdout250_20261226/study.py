"""Load the fixed inputs, check disjointness and specify paired execution order."""
from pathlib import Path
import sys, json, collections, subprocess, itertools
sys.path.insert(0, str(Path(__file__).resolve().parent))
from protocol import P, C, R, d, W, groups, kdim, core, history, rates, write, SEED, BASE
cases = json.loads((P/'cases.json').read_bytes())
work = {int(k):w for k,w in json.loads((P/'sequence.json').read_bytes()).items()}
assert len(cases)==250 and len(work[2])==200 and len(work[4])==50
assert set(cases)==set(work[2]+work[4]) and not (set(cases)&(set(core.cases)|set(core.v.cases)))
ARMS = ('Bridge','Retry')
REPS = range(4)

def number(t):
    return int(t.rsplit('_H',1)[1])

def order(t,r):
    return ARMS[::-1] if (number(t)+int(r in (1,2)))%2 else ARMS

def check():
    meta = json.loads((P/'sampling.json').read_bytes())
    assert meta['seed']==SEED and meta['commit']==BASE
    hist = history()
    seen, adj, out = set(), set(), []
    for g in groups:
        tags = sorted(t for t in cases if d.series(t)==g)
        assert tags == [f'{g}_H{i:02d}' for i in range(1,51)]
        for r in REPS:
            assert collections.Counter(order(t,r)[0] for t in tags)==dict.fromkeys(ARMS,25)
        code, rate, ddl = g.split('_')
        for t in tags:
            k = kdim(t)
            c = cases[t]
            seq = c['counts']
            assert t in work[k] and c==dict(core.v.cases[f'N{k}_120_35_01'],counts=seq,id=t,deadline_ms=int(ddl))
            assert c['ambient_C']==35 and c['limit_C']==80 and c['history_period']==2600
            assert c['entry_clock']=='history_pair' and c['tail_ms']==40 and c['plant']=='P0-S-E0'
            assert c['scene_s']==1 and len(seq)==(8 if code=='L8' else 2)
            assert (k==4)==(c.get('profile')=='central')
            ps = meta['projections'][t]
            assert set(map(int,ps))==set(rates) and seq[:2]==ps[rate]
            low, high = (3,7) if k==2 else (1,4)
            for f, pair in ps.items():
                r = int(f)
                a,b = map(tuple,pair)
                assert a!=b and (a,b) not in seen
                seen.add((a,b))
                if r in (128,160):
                    assert (a,b) not in hist
                for z,ref in zip((a,b),ps['128']):
                    assert len(z)==k and sum(z)==r and all(low*r<=10*n<=high*r for n in z)
                    def key(x):
                        return sum((128*y-r*b0)**2 for y,b0 in zip(x,ref)),tuple(x)
                    for i,j in itertools.permutations(range(k),2):
                        w = list(z)
                        w[i] -= 1
                        w[j] += 1
                        if 10*w[i]>=low*r and 10*w[j]<=high*r:
                            assert key(z)<key(w)
            for x in seq:
                assert len(x)==k and sum(x)==int(rate)
                assert all(type(a)==int and low*int(rate)<=10*a<=high*int(rate) for a in x)
            for x,y in zip(seq,seq[1:]):
                p = tuple(x),tuple(y)
                assert p[0]!=p[1] and p not in hist and p not in adj
                adj.add(p)
            out.append(dict(tag=t,series=g,classes=k,scenes=len(seq),rate=rate,deadline_ms=ddl,
                requests=int(rate)*len(seq),base128=json.dumps(ps['128'],separators=(',',':')),
                counts=json.dumps(seq,separators=(',',':')),first='|'.join(order(t,r)[0] for r in REPS)))
    assert len(adj)==550 and len(seen)==1500 and len(out)==250
    write('inputs.csv',out)
    print('PASS',len(cases),'fresh cases,',len(adj),'distinct adjacent pairs,',
          len(hist),'historical pairs,',len(adj & hist),'overlap',flush=True)

if __name__=='__main__':
    subprocess.run(['sha256sum','--quiet','-c','design.sha256'],cwd=P,check=True)
    d.preflight()
    check()

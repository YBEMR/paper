"""Post-hoc timing sensitivity, two further passes over all 150 hot inputs."""
import hashlib
from pathlib import Path
code=Path(__file__).with_name('runner.py').read_bytes()
assert hashlib.sha256(code).hexdigest()=='ea2a42bf35d6436e21e119579f351328ebf01f8c1b42bbcab67af0985ce03aa5'
s=code.decode()
s=s[:s.index('buf={};i=0')]
exec(compile(s,'<frozen solver>','exec'))
assert k==2 and limit==0
tags=[r['tag']for r in m['thermal']if r['ambient']==40]
random.Random(2026122706).shuffle(tags)
tags=tags[lane::n]
for arm in arms:
    assert solve(warm)['winner']
    if arm=='F4':block.warm(warm)
# Balance within-case position across the primary measurement and the two repeats.
for rep in (1,2):
    for t in (tags if rep==1 else reversed(tags)):
        results={}
        seq=order(t)
        for arm in seq[rep:]+seq[:rep]:
            results[arm]=solve(cases[t])
        path=out/(str(rep)+'_'+t+'.gz')
        path.write_bytes(gzip.compress(json.dumps(results,separators=(',',':'),allow_nan=False).encode(),mtime=0))
print('PASS',lane,len(tags)*6)

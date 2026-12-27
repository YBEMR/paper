"""Verify repeats against primary outcomes before summarizing any timings."""
from statistics import median,fmean
import analyze as a
import os,sys,json,gzip,lzma
from pathlib import Path
folder=Path(os.getenv('LOGDIR',a.root/'observations'))
out=Path(os.getenv('REPEATS',a.root/'hot_repeats.jsonl.xz'))
tags=sorted(x['tag']for x in a.m['thermal']if x['ambient']==40)
assert len(tags)==len(set(tags))==150
main={t:x for t,x in a.archive_rows(folder)if t in tags}
assert sorted(main)==tags
if len(sys.argv)>1:
    src=Path(sys.argv[1])
    assert {p.name for p in src.glob('*.gz')}=={str(j)+'_'+t+'.gz' for j in [1,2] for t in tags}
    with lzma.open(out,'wt',preset=4)as f:
        for t in tags:
            for j in (1,2):
                z=gzip.decompress((src/(str(j)+'_'+t+'.gz')).read_bytes()).decode()
                f.write('["'+t+'",'+str(j)+','+z+']\n')
timings={t:[r]for t,r in main.items()}
with lzma.open(out,'rt')as f:
    for line in f:
        t,j,obs=json.loads(line)
        assert j==len(timings[t]) and j in (1,2)
        seq=list(main[t])
        assert list(obs)==seq[j:]+seq[:j]
        for arm in a.arms:
            x=obs[arm];b=main[t][arm]
            assert x['cpu']>0 and x['wall']>0
            assert all(x.get(k)==b.get(k)for k in ('status','cert','winner','pairs','jobs','menu','checks')),(t,j,arm)
        timings[t].append(obs)
assert all(len(v)==3 for v in timings.values())
rows=[]
for t in tags:
    r=a.detail(t)
    for arm in a.arms:
        v=[1000*x[arm]['cpu']for x in timings[t]]
        for i,c in enumerate(v):r[arm+'_ms_'+str(i)]=c
        r[arm+'_ms_median']=median(v)
    rows.append(r)
a.table('hot_timings',rows)
results=[]
for rate in ('all',128,144,160):
    group=[r for r in rows if rate=='all' or r['rate']==rate]
    for measure in ['0','1','2','median']:
        v=[fmean(r[arm+'_ms_'+measure]for r in group)for arm in a.arms]
        results.append(dict(rate=rate,n=len(group),measure=measure,F4_ms=v[0],AS2_ms=v[1],Freq2_ms=v[2],
                    saved_vs_F4_pct=100*(1-v[2]/v[0]),saved_vs_AS2_pct=100*(1-v[2]/v[1])))
a.table('hot_sensitivity',results)
print('PASS hot 150 x 2 extra rounds x 3 methods, all decisions and certificates identical')

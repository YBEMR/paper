"""Audit direct alternate-BLAS runs and replay mapping prefixes for quality only."""
from pathlib import Path
import sys
s=Path(__file__).with_name('analyze.py').read_text()
s=s[:s.index('data={};drift=[]')].replace("here/'observations'","here/'alternate'")
exec(compile(s,'<archive utilities>','exec'))
obs=dict(read())
assert sorted(obs)==tags
results=[]
for t,r in obs.items():
    assert set(r)==({'F4','F2','AS2'} if inputs[t]['ambient']=='40' else {'F4'})
    base=r['F4']
    assert base.get('jobs',inputs[t]['jobs'])==inputs[t]['jobs']
    for a in arms:
        n,keys,w,fb=expected(a,base)
        v=base['cert'][w] if w else None
        if w:assert v[0] and max(v[2],v[3])<=80
        if a in r:
            x=r[a]
            assert x['winner']==w and x['pairs']==base['pairs'][:n]
            assert set(x['cert'])==keys and all(x['cert'][h]==base['cert'][h] for h in keys)
            assert x['status']==('ok'if w else 'temperature' if n else base['status'])
        old=historical[t,{'F2':'Lean2','F4':'Lean'}.get(a,'Lean')]
        if a in ('F4','F2'):
            assert base.get('menu','')==old['menu_hash']
            if a in r:assert int(old['checks'])==r[a]['checks']
        refw=base['winner'];ref=base['cert'][refw][1] if refw else None
        results.append(dict(tag=t,arm=a,source='measured'if a in r else 'replayed',n=n,
          J=v[1] if w else None,peak=v[2] if w else None,upper=v[3] if w else None,
          winner=w,base_J=ref,old=old['winner'],old_J=old['J'],gap=100*(v[1]/ref-1)if w else None))
rows=[]
for group in ['all','40C']:
    for a in arms:
        q=[x for x in results if x['arm']==a and (group=='all' or inputs[x['tag']]['ambient']=='40')]
        g=[x['gap'] for x in q if x['winner']]
        paired=[x for x in q if x['winner'] and x['old']]
        chk=a in ('F4','F2')
        rows.append(dict(panel=group,arm=a,n=len(q),measured=sum(x['source']=='measured' for x in q),
            solved=len(g),rate_pct=100*len(g)/len(q),mean_gap_pct=fmean(g),max_gap_pct=max(g),gt1=sum(v>1 for v in g),
            old_status_mismatch=sum(bool(x['winner'])!=bool(x['old'])for x in q) if chk else '',
            old_winner_mismatch=sum((x['winner'] or '')!=x['old']for x in q) if chk else '',
            max_abs_J_delta_vs_old=max(abs(x['J']-float(x['old_J']))for x in paired) if chk else ''))
write('robustness',rows)
write('hot40',[x for x in results if x['source']=='measured' and inputs[x['tag']]['ambient']=='40'])
print('Alternate environment PASS',len(obs),sum(map(len,obs.values())))

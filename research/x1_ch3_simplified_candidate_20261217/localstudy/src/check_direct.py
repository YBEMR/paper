from pathlib import Path
import gzip,json,csv
R=Path(__file__).resolve().parents[1]
def read(p):
    with gzip.open(p) as f:return json.load(f)
rows=[]
for f in sorted((R/'standalone').glob('*.json.gz')):
    a=read(f);tag=a['tag']
    g=read(R/'out'/f'Exact--{tag}.json.gz'); s=g['delivery']['search'];q=g['summary']
    for k in ('tag','seeds','picks','tuned','jobs_hash','local_hash','status','winner','J','certs'):assert a[k]==q[k],(tag,k)
    assert a['winner']==q['winner'] and a['J']==q['J'] and a['status']==q['status']
    assert a['certs']<=24
    rows.append(dict(tag=tag,group=q['group'],status=a['status'],seeds=len(a['seeds']),nominations=len(a['picks']),
                     J=a['J'],winner=a['winner'],certificates=a['certs'],matched=True))
assert len(rows)==145 and len({v['tag'] for v in rows})==len(rows)
with (R/'tables/direct.csv').open('w',encoding='utf-8-sig',newline='') as fp:
    w=csv.DictWriter(fp,list(rows[0]));w.writeheader();w.writerows(rows)
print('standalone cases, initial plans, nominations, safe',len(rows),*[sum(r[k] for r in rows) for k in ['seeds','nominations']],sum(bool(r['J']) for r in rows))

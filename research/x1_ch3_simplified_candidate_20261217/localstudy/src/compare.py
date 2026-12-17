"""Join formal runs with the earlier standalone literature adaptations. No new baseline solve."""
from pathlib import Path
import csv,gzip,json,statistics
R=Path(__file__).resolve().parents[1];refs={};out=[];cases=[]
for r in csv.DictReader((R/'refs/formal_baselines.csv').open(encoding='utf-8-sig')):
    key=r['arm'] if r['arm']!='J1' else 'D'
    refs.setdefault(r['tag'],{})[key]=r
assert len(refs)==88
methods=('Zhou','Li','cauws','niknafs')
for t,m in sorted(refs.items()):
    assert len(m)==5
    with gzip.open(R/'out'/f'Exact--{t}.json.gz') as f:q=json.load(f)['summary']
    assert q['group']=='formal' and all(v['jobs_hash']==q['jobs_hash'] for v in m.values())
    assert m['D']['status']==q['status']
    row=dict(tag=t,Exact=q['J'],**{a:float(m[a]['J']) if m[a]['status']=='safe' else None for a in (*methods,'D')})
    row['common']=all(row.values())
    cases.append(row)
for group in ('common','pair'):
    for name in methods:
        data=[r for r in cases if r['common'] or group=='pair' and r['Exact'] and r[name]]
        row=dict(scope=group,reference=name,n=len(data),reference_safe=sum(r[name]!=None for r in cases))
        for a in ('D','Exact'):
            row[a+'_pct']=statistics.mean(100*(1-r[a]/r[name]) for r in data)
            row[a+'_wins']=sum(r[a]<r[name]-1e-7 for r in data)
        row['change_pp']=row['Exact_pct']-row['D_pct']
        out.append(row);print(group,name,len(data),round(row['Exact_pct'],6),row['Exact_wins'])
for name,rows in [('comparison',out),('formal_energy',cases)]:
    with (R/'tables'/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)

"""Report where the acceleration changes an energy comparison and check host effects."""
from pathlib import Path
import hashlib,csv,json,statistics
from collections import defaultdict
import records as b
import analyze as a
def allocation(n):
    rank=lambda t:hashlib.sha256(('holdout-six/'+t).encode()).hexdigest()
    ix={}
    for k in (2,4):
        tags=sorted((t for t in b.tags if len(b.cases[t]['counts'][0])==k),key=rank)
        ix.update({t:i%n for i,t in enumerate(tags)})
    return ix
def analyse():
    a.data.clear()
    for t,d in b.readall():
        a.data[t]={key:a.collapse(v) for key,v in d.items()}
    panel=a.groups()
    rows=[]
    for label in ('all','tight','thermal_40','main','k2','k4'):
        ts=panel[label]
        for ref in b.lit:
            group=a.co(ts,b.ours+[ref])
            win=lambda t,z:a.energy(t,z)<a.energy(t,ref)-1.e-6
            x={t for t in group if win(t,'F4')}
            y={t for t in group if win(t,'Freq2')}
            save=lambda t:100*(1-a.energy(t,'Freq2')/a.energy(t,ref))
            rows.append(dict(panel=label,reference=ref,n=len(group),original_wins=len(x),
                fast_wins=len(y),kept=len(x&y),lost=len(x-y),gained=len(y-x),
                share_kept_pct=100*len(x&y)/len(x) if x else None,
                median_fast_saving_pct=statistics.median(map(save,group)) if group else None))
    b.write('wins',rows)
    parts=12
    allocation_map=allocation(parts)
    rows=[]
    for i in range(parts):
        ts=[t for t in b.tags if allocation_map[t]==i]
        host=(b.tables/'hosts'/('host-%s.txt'%i)).read_text().strip().split(':',1)[1].strip()
        row=dict(part=i,processor=host,n=len(ts))
        for key in b.arms:
            row[key+'_cpu_ms']=a.mean(a.data[t][key]['cpu'] for t in ts)
        row.update(cpu_cut_pct=100*(1-row['Freq2_cpu_ms']/row['F4_cpu_ms']))
        for ref in b.lit:
            z=a.compare('shard',ts,ref,a.co(ts,b.ours+[ref]))
            row[ref+'_matched']=z['matched']
            row[ref+'_fast_saving_pct']=z['fast_saving_pct']
        rows.append(row)
    b.write('shards',rows)
    # Independent all-tag checks, including previous executions on the original host.
    def read(name):
        with (b.tables/(name+'.csv')).open() as f:return list(csv.DictReader(f))
    h=read('host_check')
    assert len(h)==3700 and len(set((x['tag'],x['arm']) for x in h))==3700
    totals={x['arm']:int(x['solved']) for x in read('summary')}
    assert totals=={x['arm']:int(x['count']) for x in read('verification')}
    for k in b.ours:
        q=[x for x in h if x['arm']==k]
        print(k,len(q),'host differences', {f:sum(x[f]=='0' for x in q) for f in ['same_status','same_plan','same_maps']},
              'max abs J',max(abs(float(x['delta_J']))for x in q if x['delta_J']))
    for key in ['all','tight','thermal_40']:
        ts=panel[key]
        print(key,'solved in just one of the two proposed methods',sum(bool(a.energy(t,'F4'))!=bool(a.energy(t,'Freq2')) for t in ts))
    print('range of CPU reductions',min(x['cpu_cut_pct']for x in rows),max(x['cpu_cut_pct']for x in rows))
if __name__=='__main__':analyse()

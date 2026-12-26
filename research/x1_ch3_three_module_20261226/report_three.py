"""Build paired results by input. Comparisons use matched successes only."""
import csv,sys,collections,math,itertools,json
from pathlib import Path
from statistics import mean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ARMS,ROOT as P,cases,batches,batchof,series,key,dim
from archive_three import records,write,REPS

def ratio(ref,new):
    return 100*(new/ref-1)

def avg(x):
    return mean(x) if x else None

def read(name):
    with (P/'tables'/name).open() as f:return list(csv.DictReader(f))

def p95(x):
    return sorted(x)[math.ceil(0.95*len(x))-1]

def action(row):
    if 'replay' in row:return 'fast' if row['replay']['raised'] else 'already_fast'
    if 'picks' in row:return row['status'] if not row['checks'] else 'screen'
    if 'retry' in row:
        r=row['retry']
        if r['miss'] is not None:return 'first_miss_move'
        return 'already_fast' if r['reused'] else 'fast'
    if 'join' in row:return row['join']['chosen'] or 'join_failed'
    if row.get('resume'):return 'resume'
    if row['status'] in ('empty','proof'):return row['status']
    return 'screen'

def collect():
    seen=collections.defaultdict(list)
    labels={v['tag']:v for v in read('feasibility.csv')}
    calls,details,diffs=[],[],[]
    for t,q in records():
        g=batchof[t]
        inp=key(t)
        out=q['outputs']
        data={'tag':t,'series':series(t),'classification':labels[t]['classification']}
        detail=dict(tag=t,batch=g,counts=json.dumps(cases[t]['counts'],separators=(',',':')))
        for a in ARMS:
            r=out[a]
            clocks=[u for u in q['calls'] if u['arm']==a]
            row=r['row']
            w=row['winner']
            z=r['cert'].get(w,{})
            data.update({a:row['status'],a+'_J':z.get('J'),a+'_upper_C':z.get('upper'),
                a+'_cpu_s':mean(x['cpu'] for x in clocks),a+'_wall_s':mean(x['wall'] for x in clocks),
                a+'_checks':row['checks'],a+'_paths':len(row['after']),a+'_step':action(row)})
            detail.update({a:row['status'],a+'_step':action(row),a+'_checks':row['checks'],
                           a+'_J':z.get('J'),a+'_upper_C':z.get('upper'),a+'_winner':w})
            for x in clocks:
                calls.append(dict(batch=g,tag=t,arm=a,round=x['round'],position=x['position'],cpu_id=q['cpu'],
                             cpu_s=x['cpu'],wall_s=x['wall'],join_s=x.get('extra_ns',0)/1e9,
                             retry_s=x.get('retry_ns',0)/1e9,status=row['status'],winner=w))
        result=dict(data)
        result['input']=inp
        for a in ARMS:
            result[a+'_winner']=out[a]['row']['winner']
            for name in ['cpu','wall']:
                result[a+'_'+name+'_rounds']=[x[name] for x in q['calls'] if x['arm']==a]
        for a in ARMS[:2]:
            w,s=result[a+'_winner'],result['Three_winner']
            state=('same' if w==s else 'changed') if w and s else (
                    'gained' if s else 'lost' if w else 'neither')
            for dst in (data,result,detail):
                dst['vs_'+a]=state
                dst['delta_J_vs_'+a]=result['Three_J']-result[a+'_J'] if w and s else None
                dst['delta_pct_vs_'+a]=ratio(result[a+'_J'],result['Three_J']) if w and s else None
        if len({result[a+'_winner'] for a in ARMS})>1:diffs.append(detail)
        seen[inp].append(result)
        details.append(data)
    assert len(details)==3351 and len(seen)==3251 and len(calls)==30159
    for g in batches:write(g+'.csv',[v for v in details if batchof[v['tag']]==g])
    write('differences.csv.xz',diffs)
    write('gains.csv',[v for v in diffs if 'gained' in (v['vs_Exact'],v['vs_Slim'])],list(diffs[0]))
    write('losses.csv',[v for v in diffs if 'lost' in (v['vs_Exact'],v['vs_Slim'])])
    write('calls.csv.xz',sorted(calls,key=lambda z:(z['tag'],z['round'],z['position'])))
    overlaps=[]
    dedup=[]
    for h,rows in seen.items():
        v=rows[0].copy()
        if len(rows)>1:
            assert len(rows)==2 and {batchof[r['tag']] for r in rows}=={'legacy450','grid2401'}
            overlaps.append(dict(input_key=h,legacy450=rows[0]['tag'],grid2401=rows[1]['tag']))
            for name in v:
                if name.endswith(('_cpu_s','_wall_s')):
                    v[name]=mean(r[name] for r in rows)
                elif name.endswith('_rounds'):
                    v[name]=[mean(z) for z in zip(*(r[name] for r in rows))]
                elif name not in ('tag','series'):
                    assert all(r[name]==v[name] for r in rows),(v['tag'],name)
        dedup.append(v)
    assert len(overlaps)==100
    write('overlap.csv',overlaps)
    return [x for rows in seen.values() for x in rows],dedup

def aggregate(allrows,unique):
    summary,paired,clock,rounds,operations=[],[],[],[],[]
    sets=[(g,'all',[q for q in allrows if batchof[q['tag']]==g]) for g in batches]
    sets.append(('distinct3251','all',unique))
    sets.append(('nongrid950','all',[q for q in allrows if batchof[q['tag']]!='grid2401']))
    for g in batches:
        if g=='grid2401':continue
        for s in sorted({series(t) for t in batches[g]}):
            sets.append((g,s,[q for q in allrows if batchof[q['tag']]==g and q['series']==s]))
    for g,s,rows in sets:
        n=len(rows)
        group=dict(batch=g,series=s,n=n)
        allok=[r for r in rows if all(r[a]=='ok' for a in ARMS)]
        result=dict(**group,feasible=sum(z['classification']=='feasible' for z in rows),
            infeasible=sum(z['classification'].startswith('infeasible') for z in rows),
            unknown=sum(z['classification']=='unknown' for z in rows),all_common=len(allok))
        for a in ARMS:
            wins=[r for r in rows if r[a]=='ok']
            result.update({a+'_solved':len(wins),a+'_pct':100*len(wins)/n,
              a+'_coverage_pct':100*len(wins)/result['feasible'] if result['feasible'] else None,
              a+'_common_J':avg([r[a+'_J'] for r in allok]),
              a+'_common_cpu_s':avg([r[a+'_cpu_s'] for r in allok]),
              a+'_cpu_s':mean(r[a+'_cpu_s'] for r in rows),a+'_wall_s':mean(r[a+'_wall_s'] for r in rows)})
            certs=[r[a+'_upper_C']for r in wins]
            tm=dict(**group,arm=a,checks=sum(r[a+'_checks']for r in rows),
                max_checks=max(r[a+'_checks']for r in rows),paths=sum(r[a+'_paths'] for r in rows),
                max_paths=max(r[a+'_paths']for r in rows),max_upper_C=max(certs,default=None))
            for name in ['cpu','wall']:
                nums=[r[a+'_'+name+'_s'] for r in rows]
                tm[name+'_mean_s']=mean(nums)
                tm[name+'_median_s']=median(nums)
                tm[name+'_p95_s']=p95(nums)
            clock.append(tm)
            for step,k in sorted(collections.Counter(r[a+'_step'] for r in rows).items()):
                operations.append(dict(**group,arm=a,last_step=step,entered=k,
                    solved=sum(r[a+'_step']==step and r[a]=='ok' for r in rows)))
        summary.append(result)
        for a in ARMS[:2]:
            c=collections.Counter(r['vs_'+a] for r in rows)
            common=[q for q in rows if q['vs_'+a] in ('same','changed')]
            changes=[q['delta_pct_vs_'+a] for q in common]
            t=dict(**group,baseline=a,common=len(common),same_schedule=c['same'],
                changed_schedule=c['changed'],gained=c['gained'],lost=c['lost'],neither=c['neither'],
                delta_pp=100*(c['gained']-c['lost'])/n,
                baseline_mean_J=avg([q[a+'_J'] for q in common]),three_mean_J=avg([q['Three_J'] for q in common]),
                mean_pair_delta_pct=avg(changes),median_pair_delta_pct=median(changes) if changes else None,
                all_common_delta_pct=avg([q['delta_pct_vs_'+a] for q in allok]),lowest_delta_pct=min(changes,default=None),
                highest_delta_pct=max(changes,default=None),lower=sum(v< -1e-6 for v in changes),
                tie=sum(abs(v)<=1e-6 for v in changes),higher=sum(v>1e-6 for v in changes))
            for name in ('cpu','wall'):
                old=result[a+'_'+name+'_s']
                new=result['Three_'+name+'_s']
                t[name+'_delta_s']=new-old
                t[name+'_delta_pct']=ratio(old,new)
                t[name+'_common_delta_pct']=ratio(mean(r[a+'_'+name+'_s'] for r in common),
                    mean(r['Three_'+name+'_s'] for r in common)) if common else None
            paired.append(t)
        for i in REPS:
            r=dict(**group,round=i+1)
            for name in ('cpu','wall'):
                times={a:mean(q[a+'_'+name+'_rounds'][i] for q in rows)for a in ARMS}
                for a in ARMS:r[a+'_'+name+'_s']=times[a]
                for a in ARMS[:2]:r[name+'_delta_pct_vs_'+a]=ratio(times[a],times['Three'])
            rounds.append(r)
    for name,items in [('summary',summary),('paired',paired),('timing',clock),('rounds',rounds),('steps',operations)]:
        write(name+'.csv',items)
    print('PASS reporting',len(summary),'groups',len(allrows),len(unique))

if __name__=='__main__':aggregate(*collect())

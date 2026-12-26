"""Attribute every change in coverage to local admission and full-flow checks."""
from pathlib import Path
from statistics import mean,median
from collections import Counter,defaultdict
import csv,sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import THREE,ROOT,ARMS,cases,key,series,batches,batchof
from archive_menu import write,records
from report_menu import read,action
from prefix_audit import reference,base,rv
from explain import trace
def compact(x):
    return json.dumps(x,separators=(',',':'))
def main():
    labels={r['tag']:r for r in read('feasibility.csv')}
    with (THREE/'tables/loss_detail.csv').open() as f:prior={r['tag']:r for r in csv.DictReader(f)}
    assert len(prior)==213
    first={};groups=defaultdict(list)
    steps=[];issues=[];local={};usage=Counter();clock=defaultdict(list)
    for t,b in records():
        c=cases[t]
        old,slim,new=[b['outputs'][a]['row'] for a in ARMS]
        orig=first.setdefault(key(t),t)
        feasible=labels[t]['classification']=='feasible'
        solved=bool(new['winner'])
        before=bool(old['winner'])
        other=bool(slim['winner'])
        assert (t in prior)==(feasible and not before)
        assert not before or old['winner']==new['winner']
        assert not solved or feasible
        log=new.get('prefix',[])
        d=dict(tag=t,batch=batchof[t],canonical=orig,series=series(t),feasible=int(feasible),
               Three=old['status'],Slim=slim['status'],Unified=new['status'],triggered=int(bool(log)),
               unique_empty=len(log),regular_sizes=compact(old['menu']),unified_sizes=compact(new['menu']),
               prefix_edges=sum(z['edges'] for z in log),proposed=sum(z['proposed'] for z in log),
               accepted=sum(len(z['kept']) for z in log),checks=new['checks'],paths=len(new['after']))
        steps.append(d)
        for z in log:
            n=tuple(z['n'])
            k=c['plant'],35,c.get('profile')
            j=(n,c['deadline_ms'],c['tail_ms'],k)
            usage[j]+=1
            if j not in local:
                out,words=reference(*j)
                assert out==z
                local[j]=dict(counts=compact(n),deadline_ms=j[1],tail_ms=j[2],requests=sum(n),
                    depth=z['depth'],edges=z['edges'],proposed=z['proposed'],accepted=len(z['kept']),
                    dla_counts=compact([v[2:2+len(n)] for v in z['kept']]),assignments='|'.join(words))
        if t in prior:
            m=prior[t]
            assert int(m['relative_loss'])==other and m['canonical']==orig
            err={}
            if new['status']=='timing':
                _,k,j,H,pk,up,inlet,cl,ini=base.data(t)
                src=new['replay']['source']
                fast=[7 if f<8 else 11 for f in src]
                _,err=trace(j.tolist(),fast,cl,rv.physics(k)[4].tolist())
                assert err['lateness_ms']>0
                err['within']=err['request']-sum(map(sum,c['counts'][:err['scene']-1]))
            items={a+'_J':b['outputs'][a]['cert'].get(b['outputs'][a]['row']['winner'],{}).get('J') for a in ('Slim','Unified')}
            issues.append(dict(**d,counts=compact(c['counts']),old_loss_vs_Slim=int(other),
                         old_stage=m['failure_stage'],full_local=int(bool(new['menu']) and all(new['menu'])),
                         recovered=int(solved),Slim_step=action(slim),Unified_step=action(new),
                         first_fast_miss_scene=err.get('scene'),within=err.get('within'),task=err.get('task'),
                         device=err.get('device'),fast_late_ms=err.get('lateness_ms'),
                         previous_witness=labels[t]['prior_Retry_witness'],**items))
        z=dict(tag=t,canonical=orig,feasible=feasible,before=before,other=other,solved=solved,
               triggered=bool(log),complete=bool(new['menu']) and all(new['menu']),
               timed=bool(new['initial']),edges=d['prefix_edges'],status=new['status'])
        for a in ARMS:
            for name in ('cpu','wall'):
                z[a+'_'+name]=mean(q[name] for q in b['calls'] if q['arm']==a)
        groups[batchof[t]].append(z)
        clock[orig].append(z)
    assert len(issues)==213 and len(clock)==3251
    write('local_menus.csv',[dict(**local[u],calls=usage[u]) for u in sorted(local)])
    write('stages.csv',steps)
    write('recovery.csv',issues)
    write('remaining.csv',[v for v in issues if not v['recovered']])
    groups['nongrid950']=[q for g in batches if g!='grid2401' for q in groups[g]]
    for items in clock.values():
        z=items[0].copy()
        for a in ARMS:
            for k in ('cpu','wall'):
                z[a+'_'+k]=mean(q[a+'_'+k] for q in items)
        groups['distinct3251'].append(z)
    result=[];cost=[]
    for name,rows in groups.items():
        lost=[z for z in rows if z['other'] and not z['before']]
        oldmiss=[z for z in rows if not z['before'] and z['feasible']]
        newmiss=[z for z in rows if not z['solved'] and z['feasible']]
        result.append(dict(batch=name,n=len(rows),triggered=sum(z['triggered'] for z in rows),
                     tested_edges=sum(z['edges'] for z in rows),prior_vs_Slim=len(lost),
                     triggered_vs_Slim=sum(z['triggered'] for z in lost),
                     complete_menus_vs_Slim=sum(z['complete'] for z in lost),
                     recovered_vs_Slim=sum(z['solved'] for z in lost),
                     earlier_missed_all=len(oldmiss),recovered_all=sum(z['solved'] for z in oldmiss),
                     unique_to_Unified=sum(z['solved'] and not z['other'] and not z['before'] for z in rows),
                     remaining_feasible=len(newmiss),remaining_empty=sum(z['status']=='empty' for z in newmiss),
                     remaining_timing=sum(z['status']=='timing' for z in newmiss),
                     remaining_thermal=sum(z['status'] in ('temperature','uncertain') for z in newmiss)))
        for which,selector in [('all',lambda r:True),('no_trigger',lambda r:not r['triggered']),
              ('trigger',lambda r:r['triggered']),('restored',lambda r:r['solved'] and not r['before']),
              ('trigger_failed',lambda r:r['triggered'] and not r['solved']),
              ('common_Three',lambda r:r['before']),('infeasible',lambda r:not r['feasible'])]:
            block=[r for r in rows if selector(r)]
            if not block:continue
            t=dict(batch=name,subset=which,n=len(block))
            for unit in ('cpu','wall'):
                for a in ARMS:
                    seq=[1000*z[a+'_'+unit] for z in block]
                    t[a+'_'+unit+'_ms']=mean(seq)
                    t[a+'_'+unit+'_median_ms']=median(seq)
                t['delta_'+unit+'_ms']=t['Unified_'+unit+'_ms']-t['Three_'+unit+'_ms']
            cost.append(t)
    write('coverage.csv',result)
    write('cost.csv',cost)
    print('PASS',len(issues),'old feasible misses, including repeated labels,',len(local),'distinct empty menus')
if __name__=='__main__':main()

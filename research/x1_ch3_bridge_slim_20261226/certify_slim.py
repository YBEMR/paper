"""Read-only revalidation of all three solvers with the independent resource/thermal model."""
import os,sys,json,collections,csv,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from records import parts, read, compressed
from design_slim import P,W,R,H,C,d,ARMS,REPS,batches,batchof,cases,dim,key,series,write,pin
from audit250 import auditor
from verify5 import summary,base,rv
assert not {'slim','solver','joiner','repair','standalone','timed'}.intersection(sys.modules)
assert all(base.v.cases.get(t,c)==c for t,c in cases.items())
base.v.cases.update(cases)

def references():
    refs={}
    with (d.P/'tables'/'paired.csv').open() as f:
        for z in csv.DictReader(f):
            refs[z['tag'],'Bridge']=(z['Bridge'],z['Bridge_winner'],z['Bridge_J'],int(z['Bridge_checks']))
    for folder,h in [(R,'a30558c0db78f9e199f39088704352ea18233694d71b813c2308243f4f83dced'),
                     (H,'7c401eaf4dd8307ee3423dff0db402cf79d67940be3ec2e871dc13e5cd43653d')]:
        p=folder/'tables'/'calls.csv'
        pin(p,h)
        with p.open() as f:
            for z in csv.DictReader(f):
                if z['trial']=='1':
                    refs[z['tag'],z['arm']]=(z['status'],z['winner'],z['J'],int(z['checks']))
    p=Path(os.getenv('GRID_REF',d.B/'tables'/'grid.csv'))
    pin(p,'20bead3cf25a0e687ffca2995c89fd364a14c7143dcf5ecf76a11691f760e757')
    with p.open() as f:
        for z in csv.DictReader(f):
            refs[z['tag'],'Bridge']=(z['bridge'],z['winner'],z['J'],int(z['bridge_checks']))
    assert set(refs)=={(t,'Bridge') for t in cases}|{(t,'Retry') for t in cases if batchof[t] in ('dev250','hold250')}
    return refs

def check_one(t,q,refs,cache,used):
    c,k,j,Horizon,pk,up,inlet,cl,ini=base.data(t)
    jobs=rv.digest(j)
    data=q['outputs']
    wins=[]
    proofs=set()
    established=0
    delta={}
    for a in ARMS:
        out=data[a]
        row=out['row']
        w=row['winner']
        aa=[s for s in q['calls'] if s['arm']==a]
        assert len(aa)==len(REPS) and row['jobs']==jobs
        for i,clock in enumerate(aa):
            assert 0<clock['cpu']<600 and 0<clock['wall']<600
            assert ('extra_ns'in clock)==('join'in row) and ('retry_ns'in clock)==('retry'in row)
            assert sum(clock.get(x,0)for x in ('extra_ns','retry_ns'))<=clock['cpu']*1e9+1000
        # Solver output was byte-identical in all three trials. Each unique
        # (input, schedule) is integrated once. Each arm is checked independently.
        norm=auditor.normalize(dict(arm='Bridge',tag=t,trial=0,plans=out['plans'],cert=out['cert'],
                                     row=dict(row,cpu=aa[0]['cpu'],wall=aa[0]['wall'])))
        reason,ok=base.check(t,norm,cache)
        if reason:proofs.add(reason)
        assert ok==bool(w) and row['checks']<=384
        if ok:wins.append(a)
        for h in out['cert']:used[t,h].add(a)
        if (t,a) in refs:
            status,prior,E,n=refs[t,a]
            # Compare scientific outcomes strictly. Keep historical check-count
            # differences explicit, separate from the matched current comparison.
            assert (row['status'],w or '')==(status,prior),(t,a,status,prior,w)
            err=out['cert'][w]['J']-float(E) if w else None
            if w:assert abs(err)<1e-6
            delta[a+'_prior_checks']=n
            delta[a+'_current_checks']=row['checks']
            delta[a+'_delta_J']=err
            if row['checks']!=n:assert batchof[t]=='legacy450' and a=='Bridge', (t,a,n,row['checks'])
            established+=1
        if 'join' in row:
            ops=row['join']['tried']
            assert len(c['counts'])==2 and dim(t)==2 and len(ops)<=(3 if a=='Slim' else 5)
            if a=='Slim':assert not any(z.startswith('swap') for z in ops)
        if 'retry' in row:
            log=row['retry']
            assert a!='Bridge' and log['before']<=(382 if a=='Retry' else 383)
            assert log['reused']==(log['raised']==0)
            assert log['miss'] is None or (a=='Retry' and 0<=log['miss']<len(j))
            assert row['checks']==log['before']+int(not log['reused'])+int(log['miss'] is not None)
            assert len(row['initial'])==int(log['timed'])
            if log['timed']:
                assert all(v[0] in (7,11) for v in out['plans'][row['initial'][0]])
    rows=[data[a]['row'] for a in ARMS]
    for label in ['jobs','menu_hash','menu','patch','local','proof']:
        assert all(r.get(label)==rows[0].get(label) for r in rows[1:])
    if not any('retry'in r or 'join'in r for r in rows):
        assert data['Bridge']==data['Retry']==data['Slim']
    lo,step=summary.relaxed(c) if dim(t)==2 else ('','')
    assert not (wins and (lo==0 or proofs))
    label='feasible' if wins else 'infeasible_relaxed' if lo==0 else 'infeasible_proof' if proofs else 'unknown'
    return dict(tag=t,batch=batchof[t],series=series(t),input_key=key(t),jobs=jobs,requests=len(j),
                horizon_ticks=Horizon,history_peak_C=pk,history_upper_C=up,inlet_C=inlet,
                relaxed=lo,last_step=step,proofs='|'.join(sorted(proofs)),classification=label,
                solved_by='|'.join(wins),prior_reference_matches=established,
                **{a+'_'+k:delta.get(a+'_'+k) for a in ARMS[:2] for k in ('prior_checks','current_checks','delta_J')})

def main():
    refs=references()
    cache,used,labels={},collections.defaultdict(set),{}
    pending=dict(parts())
    while pending:
        ready=[p for p in pending if p.exists()]
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(pending))
            time.sleep(7)
            continue
        for p in ready:
            for t,q in read(p,pending.pop(p)):
                assert t not in labels
                labels[t]=check_one(t,q,refs,cache,used)
            print('checked',p.name,len(labels),len(cache),flush=True)
    assert set(labels)==set(cases) and sum(q['prior_reference_matches'] for q in labels.values())==len(refs)
    calendar={}
    for r in labels.values():
        assert calendar.setdefault(r['input_key'],r['jobs'])==r['jobs']
    assert len(calendar)==len(set(calendar.values()))==3251
    for k,q in cache.items():q['methods']='|'.join(sorted(used[k]))
    compressed('certificates.csv.xz',(cache[k] for k in sorted(cache)))
    write('feasibility.csv',[labels[t] for t in sorted(cases)])
    differences=[labels[t] for t in sorted(cases) if any(
        labels[t][a+'_current_checks']!=labels[t][a+'_prior_checks'] for a in ARMS[:2])]
    if differences:
        write('historical_checks.csv',differences)
    else:
        (P/'tables/historical_checks.csv').write_text(','.join(next(iter(labels.values())))+'\n')
    print('PASS',len(labels),len(cache),max(q['error_J'] for q in cache.values()),
          collections.Counter(q['classification'] for q in labels.values()),len(refs))

if __name__=='__main__':main()

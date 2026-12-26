"""Rebuild the calendar, check constraints and integrate all saved schedules independently."""
import os,sys,csv,collections,multiprocessing,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import ROOT,THREE,SLIM,ARMS,d,cases,batches,batchof,dim,key,series,lane
from archive_menu import parts,read,write
from archive_three import read as historical
from prefix_audit import check_local
from records import parts as prior_parts,read as prior_read
from certify_slim import base,rv,summary
assert not {'slim','three','unified','solver','joiner','repair','standalone','timed'}.intersection(sys.modules)
def by_tag(p):
    with p.open() as f:
        return {u['tag']:u for u in csv.DictReader(f)}
history=by_tag(THREE/'tables/feasibility.csv')
assert set(history)==set(cases)
def get_witnesses():
    tags={t for t,u in history.items() if u['prior_Retry_witness']}
    data={}
    for p,g in prior_parts():
        if tags.intersection(g):
            for t,q in prior_read(p,g):
                if t in tags:
                    data[t]=q['outputs']['Retry']
                    assert data[t]['row']['winner']==history[t]['prior_Retry_witness']
    assert len(data)==2
    return data
prior_winners=get_witnesses()
def check(t,q,prior,cache):
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    jobs=rv.digest(j)
    assert jobs==history[t]['jobs'] and key(t)==history[t]['input_key']
    assert up<=80 and inlet<=80
    wins=[];proofs=set();delta={}
    check_local(c,k,q['outputs']['Three'],q['outputs']['Unified'])
    for a in ARMS:
        z=q['outputs'][a];r=z['row'];w=r['winner'];v=z['cert']
        clocks=[e for e in q['calls'] if e['arm']==a]
        assert len(clocks)==3 and all(0<e['cpu']<600 and 0<e['wall']<600 for e in clocks)
        assert r['jobs']==jobs and abs(r['past']-pk)<1e-6 and abs(r['inlet']-inlet)<1e-6
        assert 0<=r['checks']<=384 and len(r['initial'])<=4
        picks=r.get('picks',r['initial'])
        assert len(picks)==len(r['after'])<=4 and set(picks)<=set(r['initial'])
        assert set(z['plans'])==set(v)==set(r['initial']+r['after'])
        assert all(v[x]['mapping']==v[y]['mapping'] for x,y in zip(picks,r['after']))
        if a in ('Unified','Three'):
            assert not r['local'] and not set(r).intersection(('patch','join','retry'))
            assert len(set(v[x]['mapping'] for x in picks))==len(picks)
            assert r.get('beam_size',0)<=384
            if 'replay' in r:
                y=r['replay']
                assert len(y['source'])==len(j) and sum(f not in (7,11) for f in y['source'])==y['raised']
                assert len(picks)==int(y['passed'])
                if y['passed']:
                    assert [u[0] for u in z['plans'][picks[0]]]==[7 if f<8 else 11 for f in y['source']]
        if r.get('diagnosis',{}).get('status')=='proven_infeasible':
            assert base.a.check_demand(r['diagnosis'],c,k,j)=='mandatory'
            proofs.add('mandatory')
        if 'proof' in r:
            assert r['status']=='proof' and not v
            proof=base.a.check_demand(r['proof'],c,k,j)
            assert proof in ('weighted','mandatory')
            proofs.add(proof)
        for h in v:
            base.verify_plan(t,h,base.np.asarray(z['plans'][h]),v[h],cache,a)
        safe=[h for h in v if v[h]['safe']]
        assert w==min(safe,key=lambda h:(v[h]['J'],h),default=None) and bool(w)==(r['status']=='ok')
        if w:wins.append(a)
        if a in ('Three','Slim'):
            prior_z=prior[a]
            assert z==prior_z,(a,t,r['status'],prior_z['row']['status'])
            delta[a]=r['checks']
    relaxed,step=summary.relaxed(c) if dim(t)==2 else ('','')
    witness=''
    if t in prior_winners:
        # Recheck the previous Retry schedule, without attributing it to any new run.
        old=prior_winners[t];witness=old['row']['winner']
        assert witness and base.verify_plan(t,witness,base.np.asarray(old['plans'][witness]),
                                       old['cert'][witness],cache,'prior_Retry')['valid']
    assert not ((wins or witness) and (relaxed==0 or proofs))
    label='feasible' if wins or witness else 'infeasible_relaxed' if relaxed==0 else 'unknown'
    assert label==history[t]['classification'] and label!='unknown'
    return dict(tag=t,batch=batchof[t],series=series(t),input_key=key(t),jobs=jobs,requests=len(j),
                horizon_ticks=H,history_peak_C=pk,history_upper_C=up,inlet_C=inlet,
                relaxed=relaxed,last_step=step,proofs='|'.join(sorted(proofs)),classification=label,
                solved_by='|'.join(wins),prior_Retry_witness=witness,
                Three_matches=1,Slim_matches=1,Three_checks=delta['Three'],Slim_checks=delta['Slim'])
def block(pair):
    p,tags=pair
    cache={};rows={};owners={}
    for (t,q),(u,old) in zip(read(p,tags),historical(THREE/'raw'/p.name,tags),strict=True):
        assert t==u
        assert owners.setdefault(lane[t],q['cpu'])==q['cpu']
        rows[t]=check(t,q,old['outputs'],cache)
    for v in cache.values():v['methods']='|'.join(sorted(v['methods']))
    return rows,cache,owners
def main():
    labels={};cache={};owners={}
    with multiprocessing.get_context('fork').Pool(int(os.getenv('AUDIT_CPUS','5'))) as pool:
        for rows,certs,cpus in pool.imap_unordered(block,parts()):
            assert not set(labels).intersection(rows)
            labels.update(rows);cache.update(certs)
            for i,u in cpus.items():assert owners.setdefault(i,u)==u
            print('checked',len(labels),len(cache),flush=True)
    assert set(labels)==set(cases) and len(owners)==len(set(owners.values()))==9
    calendars={}
    for r in labels.values():assert calendars.setdefault(r['input_key'],r['jobs'])==r['jobs']
    assert len(calendars)==len(set(calendars.values()))==3251
    rows=[labels[t] for t in sorted(labels)]
    write('feasibility.csv',rows)
    for b in batches:
        write(f'certificates_{b}.csv.xz',(cache[t,h] for t,h in sorted(cache) if batchof[t]==b))
    print('PASS',len(rows),len(cache),max(z['error_J'] for z in cache.values()),
          collections.Counter(r['classification'] for r in rows),2*len(history))

if __name__=='__main__':main()

"""Paired frozen-P0 comparison, including post-hoc equal-quality clocks."""

import argparse
from collections import defaultdict
from heapq import heappop, heappush
import importlib.util
import json
from pathlib import Path
import sys
from time import perf_counter, process_time

import numpy as np
from zhou import Trial, certify, create_window_kernel, explicit_plan, factors, run as zhou_run


ROOT = Path(__file__).resolve().parent
REG = json.loads((ROOT/'REGISTRATION.json').read_text())
CPU = process_time


def bind_module(name,path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load(source, archive, parent):
    global S, P, B, R, kernel
    sys.path.insert(0,str(source/'jetson_mixed_frequency_capacity'))
    S=bind_module('active_energy_reference',archive/'search.py')
    P=bind_module('platform_comparison_reference',parent/'compare.py')
    import base as B
    from dp import run_original, PRE_RESERVE
    from proposals import allocations, grouped, mapping
    R=B.R
    S.B,S.C,S.R=B,B.C,R
    S.run_original,S.PRE_RESERVE=run_original,PRE_RESERVE
    S.allocations,S.grouped,S.mapping=allocations,grouped,mapping
    P.S=S
    verification=json.loads((parent/'VERIFICATION.json').read_text())
    for name in ('compare.py','COMPARISON.csv','AUDIT.json','PROFILE_EVIDENCE.json','REGISTRATION.json'):
        assert S.hash_file(parent/name)==verification['files_sha256'][name],name
    # Verify the unaltered model and the parent comparison's evidence chain.
    profile=P.freeze(archive,source)
    assert json.loads((parent/'AUDIT.json').read_text())['combined_cpu_upper_s']==REG['prior_cpu_upper_s']
    kernel=create_window_kernel(R.forward)
    return profile, verification['files_sha256']


class Meter:
    def __init__(self):
        self.cpu=defaultdict(float)
        self.patches=[]

    def wrap(self,obj,attr,label):
        original=getattr(obj,attr)
        self.patches.append((obj,attr,original))
        def measured(*args,**kwargs):
            begin=CPU()
            result=original(*args,**kwargs)
            self.cpu[label]+=CPU()-begin
            return result
        setattr(obj,attr,measured)

    def restore(self):
        for obj,attr,original in reversed(self.patches):
            setattr(obj,attr,original)


def lazy(ev):
    """Same phase menu, score and lexicographic tie order as the wide parent."""
    groups=S.components(ev.case.rates)
    rates=[ev.case.rates[group[0]] for group in groups]
    if len(groups)==1:
        agenda=P.projected(ev,'KH23-WholeTask+Mixed')
        return iter(agenda), len(agenda)
    assert len(groups)==2
    alternatives=[]
    for rate in rates:
        fixed=P.options(rate)
        pool=[]
        for quota in P.ranked_quotas(fixed):
            for key in P.routes(rate,quota,fixed,True):
                score=P.window_score(ev,rate,key)
                if score is not None:
                    pool.append((score,key))
        alternatives.append(sorted(pool)[:P.REG['per_phase_menu']])
    left,right=alternatives
    a,b=map(len,groups)

    def entry(i,j):
        score0,key0=left[i]
        score1,key1=right[j]
        return score0*a+score1*b,key0,key1,i,j

    def merge():
        queue=[]
        if right:
            for i in range(len(left)):
                heappush(queue,entry(i,0))
        while queue:
            _,key0,key1,i,j=heappop(queue)
            yield P.assemble(groups,(key0,key1))
            if j+1<len(right):
                heappush(queue,entry(i,j+1))
    return merge(),len(left)*len(right)


def quota_run(case,p,method,cpu0,wall0):
    ev=S.Evaluator(case,p)
    initialization=CPU()-cpu0
    timing=Meter()
    timing.wrap(S,'allocations','quota_cpu_s')
    timing.wrap(P,'options','quota_cpu_s')
    timing.wrap(P,'ranked_quotas','quota_cpu_s')
    timing.wrap(S.C,'candidates','core_count_cpu_s')
    timing.wrap(S,'run_original','dp_cpu_s')
    records=[]
    max_trial=.13
    try:
        if method=='Construct':
            actions=P.construct(ev)
            n=len(actions)
            actions=iter(actions)
        else:
            actions,n=lazy(ev)
        generatorCpu=CPU()-cpu0-initialization
        lazyCpu=0.
        while CPU()-cpu0+max_trial+.1<REG['run_cpu_cap_s']:
            begin=CPU()
            recipe=next(actions,None)
            lazyCpu+=CPU()-begin
            if recipe is None:
                break
            P.permission(case,'KH23-WholeTask+Mixed+PhaseMap',recipe)
            result=ev.evaluate(recipe,False)
            max_trial=max(max_trial,CPU()-begin)
            records.append({'recipe':recipe,'cpu_s':CPU()-cpu0,'wall_s':perf_counter()-wall0,**result})
        return {'candidates':records,'menu_count':n,
                'termination':'natural' if len(records)==n else 'budget_exhausted',
                'initialization_cpu_s':initialization,'candidate_generation_cpu_s':generatorCpu+lazyCpu,
                # options() already includes candidates(), while Construct calls it directly.
                'quota_cpu_s':timing.cpu['quota_cpu_s']+(timing.cpu['core_count_cpu_s'] if method=='Construct' else 0.),
                'dp_cpu_s':timing.cpu['dp_cpu_s'],'thermal_probe_cpu_s':0.,
                'cert_cpu_s':sum(c.get('cert_cpu_s',0.) for c in records)}
    finally:
        timing.restore()
        ev.window.cache_clear()
        ev.bounds.cache_clear()


def quality(run, floor, target):
    times={}
    milestones={}
    entries=run['candidates']
    safe=[x for x in entries if x['status']=='safe']
    for name,value in {'first_safe':float('inf'),'exact_historical':target,
                       'historical_100_01_pct':target*1.0001,'lower_104_pct':floor*1.04}.items():
        candidate=next((r for r in safe if r['J']<=value+1e-9),None)
        times[name]={'threshold_J':value if np.isfinite(value) else None,
                     'CPU_s':candidate['cpu_s'] if candidate else None,
                     'wall_s':candidate['wall_s'] if candidate else None}
    for cut in REG['cuts_s']:
        found=[x['J'] for x in safe if x['cpu_s']<=cut]
        milestones[cut]={'safe':bool(found),'at_target':bool(found and min(found)<=target+1e-9),
                         'best_J':min(found) if found else None,
                         'certified':sum(x['cpu_s']<=cut and x['status'] in ('safe','hot','unresolved') for x in entries)}
    best=min(safe,key=lambda r:r['J'],default=None)
    return times,milestones,best


def modes_for(case, recipe):
    jobs=R.jobs([B.demand(rate) for rate in case.rates])
    who, clocks = R.map_jobs(jobs,[B.demand(rate) for rate in case.rates],[(0,*q) for q,_ in recipe])
    clocks[who==0]=np.concatenate([B.expand(code) for _,code in recipe])
    all_modes=np.where(who==1,2,clocks)
    return [all_modes[jobs.window==i] for i,_ in enumerate(case.rates)]


def independent(case,p,assignments):
    x=np.asarray(case.start)
    explicit=explicit_plan(B,case.rates,np.concatenate(assignments),case.initial)
    opening=B.period(p,explicit)
    if not case.period:
        proof=B.cert(opening,x)
        assert proof['status']=='safe'
        return {'J':proof['full_J'],'schedule_sha':explicit.digest,'interval':proof}
    from verify import replay
    following=explicit_plan(B,case.rates,np.concatenate(assignments),explicit.timing[3])
    tail=B.period(p,following)
    adequate=replay(tail,opening,x,case.period)
    assert adequate['finite_status']==adequate['tail_status']=='safe'
    return {'J':adequate['energy_J'],'schedule_sha':explicit.digest,'full_600s':adequate}


def reprice(case,p,assignment):
    """Apply the same frequency-only optimizer to the full device map."""
    rows=[]
    for style in ('fixed_low','fixed_high','reference_dp','reference_dp_reserved'):
        clock=case.initial
        candidate=[]
        for rate,modes in zip(case.rates,assignment,strict=True):
            job=R.jobs([B.demand(rate)])
            who=np.where(modes==2,1,0)
            v=modes.copy()
            if style.startswith('fixed'):
                v[who==0]=int(style.endswith('high'))
            elif np.any(who==0):
                route,_=S.run_original(job,who,clock,S.PRE_RESERVE if style.endswith('reserved') else 0)
                if len(route)!=int(np.sum(who==0)):
                    break
                v[who==0]=route
            fs=v[v<2]
            if len(fs):clock=int(fs[-1])
            candidate.append(v)
        if len(candidate)!=len(case.rates):
            rows.append({'optimizer':style,'status':'dp_no_route'})
            continue
        try:
            result=certify(B,S,p,case,candidate)
        except AssertionError:
            # Check the actual timing status before treating the variant as
            # non-deliverable. Other certificate assertions must propagate.
            job=R.jobs([B.demand(rate) for rate in case.rates])
            v=np.concatenate(candidate)
            who=np.where(v==2,1,0)
            freq=np.where(v==2,0,v)
            first=R.schedule(job,who,freq,case.initial)
            _,legal=R.verify(job,first,who,freq,case.initial)
            if legal and case.period:
                closed=R.schedule(job,who,freq,first[3])
                _,legal=R.verify(job,closed,who,freq,first[3])
            if legal:
                raise
            result={'status':'timing'}
        rows.append({'optimizer':style,**result})
    return rows


def gate(work,physics,archive):
    from dataclasses import replace
    z=factors(R)
    assert z['mode_order']==[2,0,1] and z['task_kind_order']==[1,0]
    assert all(v!='0' for v in z['minors_mJ2'])
    init=replace(work[0], rates=(12,),period=0)
    model=physics[init.model]
    t=Trial(B,model,init,kernel,REG['probe_bin_ticks'])
    snap=t.assignment[0].copy()
    cache=t.window_cache[0]
    rejected,_,_,_=t.try_place(0,0,0,min(t.start)+R.TEMP-1.)
    assert rejected=='probe_hot' and np.array_equal(t.assignment[0],snap) and t.window_cache[0] is cache
    for idx in range(12):
        assert t.try_place(0,idx,[0,1,2][idx%3],80)[0]=='accepted'
    plan=explicit_plan(B,init.rates,t.assignment[0],t.clock)
    st,en,transition,cl=plan.timing
    assert len(en)==12 and np.count_nonzero(transition[:,0]>=0)>=2
    assert np.all(transition[transition[:,0]>=0,1]-transition[transition[:,0]>=0,0]==R.SWITCH)
    assert np.min(st[:,0]-plan.job.release)>=0
    bins=t.window_cache[0][t.clock][2]
    ev=plan.events
    total=(np.diff(ev[0]) @ ev[1])
    np.testing.assert_allclose(np.sum(bins[:,:8],axis=0)*REG['probe_bin_ticks'],total,atol=1e-7,rtol=0)
    assert abs(bins[:,8].sum()*REG['probe_bin_ticks']-np.diff(ev[0]) @ model.beta[ev[2]])<1e-8
    finite=certify(B,S,model,init,t.assignment)
    period=certify(B,S,model,replace(init,period=600),t.assignment)
    assert finite['status']==period['status']=='safe'
    prior={d['case']: d for d in json.loads((archive/'preflight.json').read_text())}
    probes=[]
    for case in work:
        p=physics[case.model]
        e0=S.Evaluator(case,p)
        agenda, count=lazy(e0)
        actual=list(agenda)
        e1=S.Evaluator(case,p)
        reference=P.projected(e1,'KH23-WholeTask+Mixed'+('+PhaseMap' if len(set(case.rates))>1 else ''))
        assert actual==reference and count==len(reference),case.name
        for evaluator in (e0,e1):
            evaluator.window.cache_clear()
            evaluator.bounds.cache_clear()
        key=tuple((tuple(q),tuple(map(tuple,f))) for q,f in prior[case.name]['recipe'])
        watch=Trial(B,p,case,kernel,REG['probe_bin_ticks'])
        mapped=modes_for(case,key)
        watch.assignment=mapped
        watch.window_cache=[watch.rebuild(i) for i in range(len(mapped))]
        prediction=watch.predict(watch.timing_states())
        exact=certify(B,S,p,case,mapped)
        assert exact['status']=='safe' and abs(exact['J']-prior[case.name]['J'])<1e-7
        probes.append({'case':case.name,'same_ordered_candidates':count,
                       'probe_peak_C':float(prediction),'exact_peak_upper_C':exact['peak_hi_C'],
                       'delta_C':float(prediction-exact['peak_hi_C']),'independent_prior_J':exact['J']})
    return {'fit':z,'shared_gpu_exact_switch_count':int(np.count_nonzero(transition[:,0]>=0)),
            'hot_rollback_restored':True,'probe_heat_inputs_match_exact_integral':True,
            'small_full_timing_verified':True,'fixture_finite':finite,'fixture_period':period,
            'archived_witness_crosscheck_and_lazy_order':probes}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('research_root',type=Path)
    parser.add_argument('--parent-archive',type=Path)
    parser.add_argument('--active-archive',type=Path)
    parser.add_argument('--earlier-cpu-s',type=float,default=0.)
    args=parser.parse_args()
    begin,wall=CPU(),perf_counter()
    source=args.research_root.resolve()
    parent=(args.parent_archive or source/'jetson_platform_baseline_review').resolve()
    archive=(args.active_archive or source/'jetson_profile_active_energy_search').resolve()
    freeze, hashes=load(source,archive,parent)
    import csv
    with (parent/'COMPARISON.csv').open(encoding='utf-8',newline='') as table:
        goals={r['case']:(float(r['lower_J']),float(r['J'])) for r in csv.DictReader(table)
               if r['method']=='Construct'}
    assert set(goals)==set(REG['cases'])
    lookup={c.name:c for c in S.cases(B.H.read('histories.json'))}
    work=[lookup[name] for name in REG['cases']]
    archived_cases={c['name']:c for c in json.loads((archive/'cases.json').read_text())}
    model_def=B.H.read('five_family_models.json',B.H.SOURCE)['main']
    physics={c.model:R.Physics(model_def[c.model]) for c in work}
    for case in work:
        j=R.jobs([B.demand(rate) for rate in case.rates])
        old=archived_cases[case.name]
        assert B.recipe_hash((j.release,j.kind))==old['release_sha']
        assert tuple(old['start'])==case.start and old['initial']==case.initial
        # Deadline legality guarantees empty queues at the one-second boundaries.
        assert np.all(j.release-j.window*R.W+R.DEADLINE<=R.W)
        for rate in case.rates:
            wj=R.jobs([B.demand(rate)])
            assert np.all(np.diff(wj.release)>=R.CPU_PRE[wj.kind[:-1]])
    pre=gate(work,physics,archive)
    pre_cpu=CPU()-begin
    S.dump(ROOT/'PREFLIGHT.json',pre)
    print('Preflight passed',round(pre_cpu,3),flush=True)
    allowance=min(REG['maximum_new_cpu_s'],7200-REG['prior_cpu_upper_s'])-args.earlier_cpu_s
    assert pre_cpu<=allowance-1080,'Prefight leaves insufficient reserved formal budget'
    comparison,quality_rows,cuts,books=[],[],[],[]
    for rep in range(REG['repeats']):
        for ci,case in enumerate(work):
            floor,target=goals[case.name]
            order=REG['methods'][(rep+ci)%3:]+REG['methods'][:(rep+ci)%3]
            for method in order:
                assert CPU()-begin+REG['run_cpu_cap_s']+8<allowance
                c0,w0=CPU(),perf_counter()
                out=(zhou_run(B,S,physics[case.model],case,kernel,REG,c0,w0) if method=='Zhou-Xavier'
                     else quota_run(case,physics[case.model],method,c0,w0))
                duration,elapsed=CPU()-c0,perf_counter()-w0
                assert duration<=REG['run_cpu_cap_s'],(case.name,method,duration)
                times,milestones,best=quality(out,floor,target)
                common={'case':case.name,'method':method,'rep':rep+1}
                counts={s:sum(c['status']==s for c in out['candidates']) for s in ('safe','timing','hot','unresolved')}
                row=common|{'delivery':'safe' if best else 'no_safe_witness','termination':out['termination'],
                            'last_certificate':out.get('candidate',{}).get('status') if out.get('candidate') else None,
                            'jobs':sum(case.rates)*(case.period or 1),'eval_s':case.period or len(case.rates),
                            'J':best['J'] if best else None,'lower_J':floor,
                            'gap_pct':100*(best['J']/floor-1) if best else None,
                            'peak_upper_C':best['peak_hi_C'] if best else None,
                            'slack_ms':best['slack_ticks']*.1 if best else None,
                            'unscheduled':out.get('unscheduled',0),'menu_count':out.get('menu_count'),
                            'evaluated':len(out['candidates']),'CPU_s':duration,'wall_s':elapsed,
                            **{'n_'+k:v for k,v in counts.items()}}
                comparison.append(row)
                for key in times:
                    quality_rows.append(common|{'quality':key,**times[key],'natural_or_stop_CPU_s':duration,
                        **{name:out.get(name,0.) for name in ('initialization_cpu_s','candidate_generation_cpu_s',
                           'quota_cpu_s','dp_cpu_s','timing_cpu_s','thermal_probe_cpu_s','cert_cpu_s')}})
                for cut,entry in milestones.items():cuts.append(common|{'budget_CPU_s':cut,**entry})
                books.append(common|out|{'best':best,'target_J':target})
                print(case.name,method,rep+1,row['delivery'],row['J'],row['unscheduled'],round(duration,3),
                      times['exact_historical']['CPU_s'],flush=True)
    for row in comparison:
        match=[x['J'] for x in comparison if x['case']==row['case'] and x['J'] is not None]
        row['best_known_J']=min(match) if match else None
        z=next(x for x in comparison if x['method']=='Zhou-Xavier' and x['case']==row['case'] and x['rep']==row['rep'])
        row['Construct_saving_pct_vs_Zhou']=(100*(1-row['J']/z['J']) if row['method']=='Construct' and row['J'] and z['J'] else None)
    S.csv_out(ROOT/'COMPARISON.csv',comparison)
    S.csv_out(ROOT/'QUALITY_TIME.csv',quality_rows)
    S.csv_out(ROOT/'BUDGET_CURVES.csv',cuts)
    replay,replays_seen,attrib=[],set(),[]
    for case in work:
        for method in REG['methods']:
            subset=[v for v in books if v['case']==case.name and v['method']==method and v['best']]
            if not subset:continue
            win=min(subset,key=lambda v:v['best']['J'])
            allocation=(list(map(np.array,win['assignment'])) if method=='Zhou-Xavier'
                        else modes_for(case,win['best']['recipe']))
            stamp=B.recipe_hash(allocation)
            if (case.name,stamp) not in replays_seen:
                check=independent(case,physics[case.model],allocation)
                assert abs(check['J']-win['best']['J'])<1e-6
                replay.append({'case':case.name,'assignment_sha':stamp,**check})
                replays_seen.add((case.name,stamp))
            if method in ('Construct','Zhou-Xavier'):
                attrib.append({'case':case.name,'method':method,'assignment_sha':stamp,
                               'shared_frequency_reprice':reprice(case,physics[case.model],allocation),
                               'counts_by_window':[np.bincount(
                                   j.kind*3+a,minlength=6).tolist()
                                   for j,a in zip((R.jobs([B.demand(rate)]) for rate in case.rates),allocation)]})
    S.dump(ROOT/'SEARCH_LOG.json.gz',books)
    S.dump(ROOT/'CONTINUOUS_CERTIFICATES.json.gz',replay)
    S.dump(ROOT/'MAPPING_REPRICE.json',attrib)
    measured=CPU()-begin
    assert measured<allowance
    S.dump(ROOT/'AUDIT.json',{'CPU_s':measured,'wall_s':perf_counter()-wall,'preflight_CPU_s':pre_cpu,
                             'optimization_CPU_s':sum(x['CPU_s'] for x in comparison),
                             'earlier_local_CPU_s':args.earlier_cpu_s,
                             'cumulative_CPU_upper_s':REG['prior_cpu_upper_s']+args.earlier_cpu_s+measured,
                             'complete_runs':len(comparison),'unique_independent_certificates':len(replay),
                             'frozen_profile_fingerprints':freeze,'parent_fingerprints':hashes,
                             'same_tasks_and_histories':True})


if __name__=='__main__':
    main()

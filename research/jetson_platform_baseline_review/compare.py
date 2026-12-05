"""Fixed-contract P0 comparison with explicit KH23 projection and extensions."""

import argparse
import importlib.util
from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter, process_time

import numpy as np


ROOT = Path(__file__).resolve().parent
REG = json.loads((ROOT / 'REGISTRATION.json').read_text())


def freeze(archive, source):
    audit = json.loads((archive / 'audit.json').read_text())
    assert abs(REG['prior_cpu_upper_s'] - audit['combined_upper_s']) < .001
    assert S.hash_file(archive / 'search.py') == audit['local_preregistration']['search.py']
    expected = S.B.read('frozen_inputs.json')
    for name, sha in expected.items():
        if name.startswith('previous/'):
            path = S.B.PRIOR / name.split('/', 1)[1]
        else:
            path = (S.B.H.HERE if name == 'histories.json' else S.B.H.SOURCE) / name
        assert S.hash_file(path) == sha == audit['frozen_inputs'][name], path
    profile = json.loads((archive / 'PROFILE_P0.json').read_text())
    assert profile['profile'] == REG['profile']
    for name, value in S.R.E.items():
        if name != 'timing_source':
            assert profile['electrical'][name] == value, name
    evidence = json.loads((ROOT / 'PROFILE_EVIDENCE.json').read_text(encoding='utf-8'))
    assert evidence['freeze']['selected_profile'] == REG['profile']
    assert evidence['freeze']['numerical_overrides'] == {}
    assert S.hash_file(source / 'jetson_xavier_reference_model/five_family_models.json') == expected['five_family_models.json']
    return S.hash_file(archive / 'PROFILE_P0.json'), S.hash_file(ROOT / 'PROFILE_EVIDENCE.json')


def options(rate):
    """Enumerate both whole-device count projections at each allowed uniform clock."""
    result = {}
    n = rate // 2
    for freq in (0, 1):
        counts, load, energy, _, lat, tail = S.C.candidates((n, n), {}, freq)
        legal = np.flatnonzero((lat <= S.R.DEADLINE) & (tail <= S.R.W) & (counts.sum(axis=1) < rate))
        result[freq] = {tuple(map(int, counts[i])): (float(energy[i]), float(load[i]), int(lat[i])) for i in legal}
    return result


def ranked_quotas(fixed):
    """Nominate a reference-energy front plus slack and utilization representatives."""
    top = []
    width = REG['case_menu_quota_fronts']
    for freq in (0, 1):
        menu = fixed[freq]
        top.extend(sorted(menu, key=lambda q:(menu[q][0], q))[:width])
        top.extend(sorted(menu, key=lambda q:(menu[q][2], menu[q][0], q))[:2])
        top.extend(sorted(menu, key=lambda q:(menu[q][1], menu[q][0], q))[:2])
    return tuple(dict.fromkeys(top))


def fixed_route(rate, q, freq):
    return q, ((freq, rate - sum(q)),)


def routes(rate, q, fixed, mixed):
    # Algorithm 3 starts at maximum frequency. There is one controllable PE
    # and just one lower frequency here, so the legal comparison is exhausted.
    result = [fixed_route(rate, q, freq) for freq in (1, 0) if q in fixed[freq]]
    if mixed:
        result += [S.dp_action(rate, q, clk, reserve)
                   for clk, reserve in product((0, 1), (0, S.PRE_RESERVE))]
    return tuple(dict.fromkeys(r for r in result if r is not None and all(n > 0 for _,n in r[1])))


def window_score(ev, rate, key):
    closed = ev.window(rate, key, key[1][-1][0])
    if closed is None:
        return None
    return closed[2]


def assemble(groups, keys):
    return tuple(key for group, key in zip(groups, keys, strict=True) for _ in group)


def projected(ev, method):
    case = ev.case
    groups = S.components(case.rates)
    rates = [case.rates[g[0]] for g in groups]
    menus = {r: options(r) for r in dict.fromkeys(rates)}
    mixed = method != 'KH23-WholeTask'
    remap = method.endswith('+PhaseMap')
    agenda = {}
    if remap:
        alternatives = []
        for rate in rates:
            pool = []
            for q in ranked_quotas(menus[rate]):
                for key in routes(rate, q, menus[rate], mixed):
                    score = window_score(ev, rate, key)
                    if score is not None:
                        pool.append((score, key))
            alternatives.append(sorted(pool)[:REG['per_phase_menu']])
        for nodes in product(*alternatives):
            agenda[assemble(groups, [n[1] for n in nodes])] = sum(n[0]*len(g) for n,g in zip(nodes,groups))
    else:
        high = max(rates)
        for quota in ranked_quotas(menus[high]):
            # A common per-network DLA shares vector is the whole-task analogue
            # of a mapping kept across scenarios. Exact counts round ties up.
            alternatives = []
            for rate in rates:
                q = tuple((n*rate+high//2)//high for n in quota)
                choices = [(s, key) for key in routes(rate,q,menus[rate],mixed)
                           if (s := window_score(ev,rate,key)) is not None]
                alternatives.append(choices)
            for nodes in product(*alternatives):
                agenda[assemble(groups, [n[1] for n in nodes])] = sum(n[0]*len(g) for n,g in zip(nodes,groups))
    return sorted(agenda, key=lambda key:(agenda[key],key))


def construct(ev):
    """Use the previously validated capacity construction and ordinary DP."""
    agenda = []
    for recipe in S.initial_recipes(ev):
        score = sum(window_score(ev, rate, key) for rate,key in zip(ev.case.rates,recipe))
        agenda.append((score, recipe))
    return [r for _,r in sorted(agenda)]


def permission(case, method, recipe):
    groups = S.components(case.rates)
    for g in groups:
        assert len({recipe[w] for w in g}) == 1
    if method == 'KH23-WholeTask':
        assert all(len(route)==1 for _,route in recipe)
    if method in ('KH23-WholeTask', 'KH23-WholeTask+Mixed'):
        high = max(case.rates)
        quota = recipe[case.rates.index(high)][0]
        assert all(key[0] == tuple((q*r+high//2)//high for q in quota)
                   for r,key in zip(case.rates,recipe))


def run(case, model, method, floor):
    clock, wall = process_time(), perf_counter()
    ev = S.Evaluator(case, model)
    if method == 'Construct':
        agenda = construct(ev)
    elif method.endswith('+PhaseMap') and len(set(case.rates))==1:
        agenda = projected(ev, 'KH23-WholeTask+Mixed')
    else:
        agenda = projected(ev, method)
    generation_s = process_time()-clock
    scores, trace, best = [], [], None
    cert_max = .15
    for recipe in agenda:
        if process_time()-clock + cert_max + .15 >= REG['per_run_cpu_limit_s']:
            break
        permission(case, method, recipe)
        begin = process_time()
        answer = ev.evaluate(recipe, False)
        elapsed = process_time()-clock
        cert_max = max(cert_max, process_time()-begin)
        row = {'recipe': recipe, 'cpu_s': elapsed, 'wall_s': perf_counter()-wall, **answer}
        scores.append(row)
        if answer['status']=='safe' and (best is None or answer['J'] < best['J']):
            assert answer['J']>=floor-1e-8
            trace.append((elapsed, row['wall_s'], answer['J']))
            best = row
    cpu = process_time()-clock
    assert cpu <= REG['per_run_cpu_limit_s'], (case.name,method,cpu)
    stats = {'case':case.name,'method':method,'jobs':sum(case.rates)*(case.period or 1),'eval_s':case.period or len(case.rates),
             'lower_J':floor,'delivery':'safe' if best else 'no_safe_witness',
             'J':best['J'] if best else None,'gap_pct':100*(best['J']/floor-1) if best else None,
             'peak_upper_C':best['peak_hi_C'] if best else None,'slack_ms':best['slack_ticks']*.1 if best else None,
             'cpu_s':cpu,'wall_s':perf_counter()-wall,'generation_cpu_s':generation_s,
             'first_safe_cpu_s':trace[0][0] if trace else None,'first_safe_wall_s':trace[0][1] if trace else None,
             'scored':len(scores),'menu':len(agenda),'completed_menu':len(scores)==len(agenda)}
    for status in ('timing','safe','hot','unresolved'):
        stats['n_'+status] = sum(r['status']==status for r in scores)
    for stamp in REG['budget_milestones_cpu_s']:
        values = [v[2] for v in trace if v[0]<=stamp]
        stats[f'J_at_{stamp}s'] = values[-1] if values else None
    ev.window.cache_clear()
    ev.bounds.cache_clear()
    return stats, {'summary': stats, 'best':best,'incumbents':trace,'candidates':scores}


def preflight(cases, physics, known):
    # Independent tuple mapping/count checks and published safe witnesses.
    output=[]
    for case in cases:
        ev=S.Evaluator(case,physics[case.model])
        rate=max(case.rates)
        menus=options(rate)
        assert menus[1] and ranked_quotas(menus)
        base=S.Evaluator(case,physics[case.model]); recipe=S.initial_windows(base,rate)[0]
        permission(case,'KH23-WholeTask', tuple(fixed_route(r, tuple((q*r+rate//2)//rate for q in recipe[0]),1)
                                                for r in case.rates))
        previous=known[case.name]
        assert previous['status']=='safe'
        safe=ev.evaluate(tuple((tuple(q),tuple(map(tuple,f))) for q,f in previous['recipe']),False)
        assert safe['status']=='safe' and abs(safe['J']-previous['J'])<1e-7
        for ev0 in (ev,base):ev0.window.cache_clear();ev0.bounds.cache_clear()
        output.append({'case':case.name,'legal_high_counts':len(menus[1]),'legal_low_counts':len(menus[0]),
                       'archive_witness_energy_J':safe['J'],'archive_peak_upper_C':safe['peak_hi_C']})
    return output


def main():
    global S
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('research_root', type=Path)
    parser.add_argument('--active-archive', type=Path)
    parser.add_argument('--earlier-cpu-s', default=0.,type=float)
    args=parser.parse_args()
    t0,w0=process_time(),perf_counter()
    source=args.research_root.resolve()
    active=(args.active_archive or source/'jetson_profile_active_energy_search').resolve()
    sys.path.insert(0,str(source/'jetson_mixed_frequency_capacity'))
    spec=importlib.util.spec_from_file_location('xavier_active_search',active/'search.py')
    S=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=S
    spec.loader.exec_module(S)
    import base as B
    from proposals import allocations, grouped, mapping
    from dp import run_original, PRE_RESERVE
    S.B,S.C,S.R=B,B.C,B.R
    S.allocations,S.grouped,S.mapping,S.run_original,S.PRE_RESERVE=allocations,grouped,mapping,run_original,PRE_RESERVE
    data_hash,evidence_hash=freeze(active,source)
    cases={v.name:v for v in S.cases(B.H.read('histories.json'))}
    work=[cases[name] for name in REG['cases']]
    physics={key:B.R.Physics(value) for key,value in B.H.read('five_family_models.json',B.H.SOURCE)['main'].items()
             if key in {case.model for case in work}}
    old={d['name']:d for d in json.loads((active/'cases.json').read_text())}
    for case in work:
        jobs=B.R.jobs([B.demand(x) for x in case.rates]); h=old[case.name]
        assert B.recipe_hash((jobs.release,jobs.kind))==h['release_sha']
        assert tuple(h['start'])==case.start and h['initial']==case.initial
    lower={r:S.lower_bound(r) for r in set(r for case in work for r in case.rates)}
    known={d['case']:d for d in json.loads((active/'preflight.json').read_text())}
    pre=preflight(work,physics,known)
    pre_cpu=process_time()-t0
    S.dump(ROOT/'PREFLIGHT.json',pre)
    print('Preflight passed', len(pre), 'CPU seconds',pre_cpu,flush=True)
    result, ledgers=[],[]
    max_cpu=min(REG['additional_cpu_limit_s'],REG['aggregate_cpu_limit_s']-REG['prior_cpu_upper_s'])-args.earlier_cpu_s
    for idx,case in enumerate(work):
        order=REG['methods'][idx%4:]+REG['methods'][:idx%4]
        floor=sum(lower[r][0] for r in case.rates)*(case.period or 1)
        local={}
        for method in order:
            assert process_time()-t0+20<max_cpu
            stats, book=run(case,physics[case.model],method,floor)
            local[method]=stats
            ledgers.append(book)
            print(case.name,method,stats['delivery'],stats['J'],stats['cpu_s'],stats['scored'],flush=True)
        best=min((p['J'] for p in local.values() if p['J'] is not None),default=None)
        construct_j=local['Construct']['J']
        for method in REG['methods']:
            r=local[method]
            r['best_known_J']=best
            r['Construct_saving_pct_vs_method']=100*(1-construct_j/r['J']) if r['J'] and construct_j else None
            result.append(r)
        S.csv_out(ROOT/'COMPARISON.csv',result)
    checked={}
    for book in ledgers:
        if book['best']:
            row=book['summary']; case=cases[row['case']]; key=(case.name,S.fingerprint(book['best']['recipe']))
            if key not in checked:
                checked[key]=S.reprice(case,physics[case.model],book['best']['recipe'])
            replay=checked[key]
            assert abs(replay['winner_J']-row['J'])<1e-6
            book['independent_replay']=replay
    S.dump(ROOT/'CANDIDATES.json.gz',ledgers)
    cpu=process_time()-t0
    S.dump(ROOT/'AUDIT.json',{'cpu_s':cpu,'wall_s':perf_counter()-w0,'preflight_cpu_s':pre_cpu,
                            'solver_cpu_s':sum(r['cpu_s'] for r in result),
                            'combined_cpu_upper_s':REG['prior_cpu_upper_s']+args.earlier_cpu_s+cpu,
                            'earlier_local_cpu_s':args.earlier_cpu_s,'profile_sha256':data_hash,
                            'profile_evidence_sha256':evidence_hash,'independent_replays':len(checked),
                            'lower_bound_duals':lower,'frozen_inputs':B.read('frozen_inputs.json')})
    assert cpu<max_cpu


if __name__=='__main__':
    main()

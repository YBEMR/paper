"""Rebuild the three comparison tables from archived receipts. Standard library only.

The default run requires all receipts and the independent physical audit.
--partial is for live diagnostics only: process complete tags, skip the audit
and write only under check/partial/. Positive deltas mean an energy increase.
"""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean, median
import struct

ROOT = Path(__file__).resolve().parents[1]
ARMS = ('Base','Exact','ThreeCap','OneCap','EnergyOnly','OneEach','ThreeTwo',
        'ZeroPhase','Sync','Dedup','OneRecipe','Simple')
GROUPS = ('formal','registered','thermal','mixed_thermal','prior_holdout','new_holdout',
          'new','novel','probe','K2','K4','all')
EPS = 1e-7


def read(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def write(folder, name, rows):
    with (folder/name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        w.writeheader()
        w.writerows(rows)


def delta(a,b):
    return 100*(a/b-1) if a is not None and b is not None else None


def best(cert, ids):
    return min((k for k in ids if cert[k]['safe']),
               key=lambda k:(cert[k]['J'],k),default=None)


def verify(tag, arm, rec, audit):
    sm, d, cert = rec['summary'], rec['delivery'], rec['certificates']
    s, case = d['search'] or {}, d['case']
    assert sm['tag']==tag and sm['arm']==arm and sm['K']==len(case['counts'][0])
    assert sm['limit_C']==case['limit_C'] and sm['jobs_hash']==d['jobs_hash']
    assert sm['local_hash']==s.get('local_hash') and sm['checks']==s.get('screen_attempts',0)
    assert 0<=sm['checks']<=384 and 0<=s.get('screened',0)<=128 and not s.get('timeout')
    assert len(cert)==sm['certs']==s.get('certs',0)<=24
    events = s.get('events',[])
    seeds,picks,tuned = sm['seeds'],sm['picks'],sm['tuned']
    assert seeds==[k['id'] for k in events if k['stage']=='construct']
    assert picks==s.get('seeds_for_joint',[]) and tuned==s.get('joint_results',[])
    assert len(seeds)==len(set(seeds))<=20 and len(picks)==len(tuned)<=4
    assert set(seeds+tuned)==set(cert)=={k['id'] for k in events}
    assert len(events)==len(cert)
    assert best(cert,seeds)==s.get('seed_best')
    safe = [k for k in seeds if cert[k]['safe']]
    assert set(picks)<=set(safe or seeds) and bool(s.get('hot_recovery'))==bool(seeds and not safe)
    assert len(picks)==len({cert[k]['mapping'] for k in picks})
    assert len(picks)==min(4,len({cert[k]['mapping'] for k in (safe or seeds)}))
    assert all(cert[i]['mapping']==cert[j]['mapping'] for i,j in zip(picks,tuned))
    winner = best(cert,seeds+tuned)
    assert winner==d['winner']==sm['winner']==s.get('winner')
    assert d['certificate']==cert.get(winner) and d['status']==sm['status']
    assert sm['J']==cert.get(winner,{}).get('J') and sm['upper_C']==cert.get(winner,{}).get('upper')
    if winner:
        assert d['status']=='safe' and d['history']['safe'] and sm['upper_C']<=case['limit_C']
        assert cert[winner]['unc']==0 and cert[winner]['slack_ms']>=0
        assert len(d['plan'])==sum(map(sum,case['counts']))*case['scene_s']
        assert hashlib.sha256(b''.join(struct.pack('<3q',*row) for row in d['plan'])).hexdigest()==winner
    else:
        status = ('invalid_history' if not d['history']['safe'] else
                  'proven_infeasible' if d['diagnosis'].get('status')=='proven_infeasible'
                  else 'no_safe_schedule_found')
        assert d['plan'] is None and d['status']==status
    if audit is not None:
        row = audit[tag,arm]
        assert row['file']==f'{arm}--{tag}.json.gz' and row['status']==sm['status']
        assert row['winner']==(winner or '') and row['result']==('verified' if winner else 'no_winner')
        if winner:
            assert abs(float(row['J'])-sm['J'])<1e-6
            assert abs(float(row['upper_C'])-sm['upper_C'])<1e-6 and float(row['margin_C'])>=0
    return len(safe)


def collect_templates(templates, rec):
    case = rec['delivery']['case']
    assert len(rec['templates'])==len(case['counts'])
    for n, t in zip(case['counts'],rec['templates']):
        k,dl,tail,el = len(n),case['deadline_ms']*10,case['tail_ms']*10,case['plant'].split('-')[-1]
        assert (t['K'],t['count'],t['dl'],t['tail'],t['electrical'])==(k,n,dl,tail,el)
        key = (k,tuple(n),dl,tail,el,case.get('profile','') if k==4 else '')
        if key in templates:
            assert templates[key][0]==t, key
            templates[key][1]+=1
        else:
            assert t['valid']<=t['visits']<=5*t['valid']
            assert set(t['arms'])==set(ARMS) and t['arms']['Exact']==t['arms']['Base']
            templates[key]=[t,1]


def template_rows(templates):
    rows = []
    for (k,n,dl,tail,el,profile),(t,freq) in sorted(templates.items()):
        for arm in ARMS:
            s = t['arms'][arm]
            phases = 1 if arm=='ZeroPhase' else 2 if arm in ('Sync','Simple') else 4
            assert s['trials']==s['quotas']*phases and s['kept']<=s['legal']<=s['trials']
            assert s['kept']<=s['pairs']*(1 if arm=='OneRecipe' else 3) and s['pairs']<=32
            # visits and valid describe the same five-threshold reference for every arm.
            rows.append(dict(K=k,counts=' '.join(map(str,n)),dl=dl,tail=tail,electrical=el,
                             profile=profile,occurrences=freq,arm=arm,prefixes=t['prefixes'],
                             valid=t['valid'],visits=t['visits'],**s))
    return rows


def scope(row,name):
    if name=='all': return True
    if name=='registered': return row['group'] not in ('new','novel','probe')
    if name in ('K2','K4'): return row['K']==int(name[1])
    return row['group']==name


def summarize(rows):
    results=[]
    for name in GROUPS:
        for arm in ARMS:
            group=[r for r in rows if r['arm']==arm and scope(r,name)]
            if not group: continue
            common=[r for r in group if r['delta_pct'] is not None]
            diffs=[r['delta_pct'] for r in common]
            core=[r['vs_core_pct'] for r in group if r['vs_core_pct'] is not None]
            wins=sum(r['J']<r['Base_J']-EPS for r in common)
            losses=sum(r['J']>r['Base_J']+EPS for r in common)
            a=dict(scope=name,arm=arm,n=len(group),
                   base_safe=sum(r['Base_status']=='safe' for r in group),
                   safe=sum(r['status']=='safe' for r in group),common=len(common),
                   lost=sum(r['Base_status']=='safe' and r['status']!='safe' for r in group),
                   gained=sum(r['Base_status']!='safe' and r['status']=='safe' for r in group),
                   changed_status=sum(r['Base_status']!=r['status'] for r in group),
                   local_compared=sum(r['local_changed'] is not None for r in group),
                   local_changed=sum(bool(r['local_changed']) for r in group),
                   same_winner=sum(r['same_plan'] for r in common),
                   wins=wins,ties=len(common)-wins-losses,losses=losses,
                   reused=sum(bool(r['reused']) for r in group))
            if diffs:
                a.update(mean_pct=mean(diffs),median_pct=median(diffs),abs_mean_pct=mean(map(abs,diffs)),
                         min_pct=min(diffs),best=common[diffs.index(min(diffs))]['tag'],
                         max_pct=max(diffs),worst=common[diffs.index(max(diffs))]['tag'])
            if core:
                a.update(core_common=len(core),core_mean_pct=mean(core),core_max_pct=max(core))
            results.append(a)
    return results


def main(partial):
    assert __debug__
    dest = ROOT/('check/partial' if partial else 'tables')
    ref = read(ROOT/'refs/previous.json.gz')
    cases={}
    for source in ('extra','novel','probes'):
        cases.update(json.loads((ROOT/(source+'.json')).read_text(encoding='utf-8')))
    tags=list(ref)+[t for t in cases if t not in ref]
    assert len(ref)==133 and len(set(tags))==len(tags)==145 and len(ARMS)==12
    expected={(t,a) for t in tags for a in ARMS}
    audit=None
    if not partial:
        assert {p.name for p in (ROOT/'out').glob('*.json.gz')}=={f'{a}--{t}.json.gz' for t,a in expected}
        with (dest/'audit.csv').open(encoding='utf-8-sig') as f:
            records=list(csv.DictReader(f))
            audit={(r['tag'],r['arm']):r for r in records}
        assert set(audit)==expected and len(records)==len(expected)
    rows=[]; templates={}
    for tag in tags:
        paths={a:ROOT/'out'/f'{a}--{tag}.json.gz' for a in ARMS}
        if partial and not all(p.exists() for p in paths.values()): continue
        old=ref.get(tag,{})
        seen={}
        for arm,path in paths.items():
            rec=read(path)
            n_safe=verify(tag,arm,rec,audit)
            sm,d=rec['summary'],rec['delivery']
            assert sm['group']==old.get('group','probe')
            if tag in cases: assert d['case']==cases[tag]
            if arm=='Base':
                assert all(sm[k]==v for k,v in old.items() if k!='Core_J')
                base,db=sm,d
            assert all(d[k]==db[k] for k in ('case','history','entry','initial_rise_K','H_ticks','jobs_hash'))
            if arm=='Exact':
                assert sm['reused'] is None and all(sm[k]==v for k,v in base.items() if k!='arm')
                assert d['plan']==db['plan'] and d['certificate']==db['certificate']
                collect_templates(templates,rec)
            else:
                assert not rec['templates']
            if sm['reused']:
                origin=seen[sm['reused']]
                assert arm not in ('Base','Exact') and all(sm[k]==v for k,v in origin.items() if k not in ('arm','reused'))
            seen[arm]=sm
            diff=delta(sm['J'],base['J'])
            assert (sm['local_hash'] is None)==(base['local_hash'] is None)
            rows.append(dict(tag=tag,group=sm['group'],arm=arm,K=sm['K'],scenes=len(d['case']['counts']),
                             Base_status=base['status'],status=sm['status'],Base_J=base['J'],J=sm['J'],
                             delta_pct=diff,same_plan=sm['winner']==base['winner'] if diff is not None else None,
                             core_J=old.get('Core_J'),vs_core_pct=delta(sm['J'],old.get('Core_J')),
                             checks=sm['checks'],seeds=len(sm['seeds']),safe_seeds=n_safe,picks=len(sm['picks']),
                             certs=sm['certs'],limit_C=sm['limit_C'],upper_C=sm['upper_C'],reused=sm['reused'],
                             local_changed=(sm['local_hash']!=base['local_hash']) if sm['local_hash'] else None,
                             local_hash=sm['local_hash'],Base_local_hash=base['local_hash'],
                             winner=sm['winner'],Base_winner=base['winner']))
    if not rows: raise SystemExit('No complete input cases')
    summary=summarize(rows)
    ts=template_rows(templates)
    if not partial:
        assert len(rows)==1740 and len(summary)==len(ARMS)*len(GROUPS)
        assert next(r for r in summary if r['scope']=='registered')['n']==109
    dest.mkdir(exist_ok=True,parents=True)
    for filename,data in [('cases.csv',rows),('templates.csv',ts),('summary.csv',summary)]:
        write(dest,filename,data)
    for row in summary:
        if row['scope']=='all':
            print(row['arm'], *(row[k] for k in ('safe','lost','gained','same_winner','wins','ties','losses')),
                  round(row.get('mean_pct',0),6),row.get('worst','-'))
    print('Partial, no physical audit' if partial else 'Full receipts and audit checked',
          len(rows)//len(ARMS),'cases,',len(templates),'distinct templates')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--partial', action='store_true')
    main(p.parse_args().partial)

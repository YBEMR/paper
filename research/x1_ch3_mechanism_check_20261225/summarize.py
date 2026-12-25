"""Paired summaries from the five locked arms, with the rescue kept separate."""
from io_check import *
import statistics as st
import collections
import sys
from itertools import chain

def group_for(t):
    tag=t.removeprefix('U')
    return ('new' if t!=tag else 'old')+'_'+('primary' if tag.startswith(('D','L')) else 'long' if tag.startswith('S') else 'thermal')

def groups(tags):
    result=collections.defaultdict(list)
    for t in sorted(tags):
        gr=group_for(t); c=C[t]; v=t.removeprefix('U')
        result[gr].append(t)
        if gr.endswith('primary'):
            result[f"{gr}_K{len(c['counts'][0])}"].append(t)
        if not gr.endswith('thermal'):
            result[gr+'_'+v.rsplit('_',1)[0]].append(t)
    return result

def describe(data):
    if not data:return {}
    return dict(mean_pct=st.mean(data),median_pct=st.median(data),minimum_pct=min(data),maximum_pct=max(data))

def paired(a,b,tags):
    common=[t for t in tags if a.get(t) is not None and b.get(t) is not None]
    dif=[b[t]-a[t] for t in common]
    win=sum(x>EPS for x in dif); loss=sum(x< -EPS for x in dif)
    sa={t for t in tags if a.get(t) is not None}
    sb={t for t in tags if b.get(t) is not None}
    return dict(n=len(tags),safe=len(sa),ref_safe=len(sb),gained=len(sa-sb),lost=len(sb-sa),paired=len(common),
                **describe([100*(1-a[t]/b[t]) for t in common]),win=win,tie=len(common)-win-loss,loss=loss)

def archive(partial=False):
    old=collections.defaultdict(list)
    for f in sorted((PREV/'raw').glob('*.jsonl.xz')):
        if not f.name.startswith(('MP','Scale')):continue
        for ln in lzma.open(f):
            d=json.loads(ln);old[d['tag']].append(d)
    assert len(old)==502 and sum(map(len,old.values()))==532
    if not partial:assert {t for t in C if not t.startswith('U')}==set(old)
    return old

def stats(partial=False):
    old=archive(partial)
    energy_map={a:{} for a in ARMS}
    table=[];reproduction=[];changed=[];runrows=[]
    search={}
    status={}
    for g in rows(partial=partial):
        t=g['tag'];runs=g['runs']
        search[t]={};status[t]={}
        b=dict(tag=t,panel=group_for(t))
        for a in ARMS:
            z=runs[a]
            s=z['search']
            energy_map[a][t]=b[a+'_J']=energy(z)
            b[a+'_status']=status[t][a]=z['status']
            w=z['winner']
            cert=z['certs'].get(w,{})
            picks=s.get('seeds_for_joint',[])
            search[t][a]=dict(picks=picks,winner=w,local_hash=s.get('local_hash'))
            runrows.append(dict(tag=t,arm=a,status=z['status'],J=energy(z),peak_C=cert.get('peak'),upper_C=cert.get('upper'),
                slack_ms=cert.get('slack_ms'),quota=z['scan'].get('quota',0),prefixes=z['scan'].get('prefixes',0),
                local_trials=z['scan'].get('recipes',0),edges=sum(s.get('expanded',[])),cut=sum(s.get('cut',[])),
                full_checks=s.get('screen_attempts',0),screened=s.get('screened',0),seeds=s.get('attempts',0),
                tuned=len(picks),certs=len(z['certs']),timeout=int(s.get('timeout',False))))
        table.append(b)
        for expected in old.get(t,[]):
            try:err=check_same(expected,runs['Base'])
            except AssertionError as ex:raise AssertionError((t,ex)) from ex
            reproduction.append(dict(tag=t,source=expected['arm'],status=expected['status'],same_calendar=1,
                 same_menu=1,same_events=1,same_winner=1,same_candidates=1,abs_error_J=err))
        for a,ref in [('A','Base'),('B','Base'),('C','Base'),('D','C'),('D','Base')]:
            u,v=energy_map[a][t],energy_map[ref][t]
            if (u is None)!=(v is None) or (u is not None and abs(u-v)>EPS):
                changed.append(dict(tag=t,arm=a,ref=ref,J=u,ref_J=v,change='gained' if v is None else 'lost' if u is None else 'win' if u<v else 'loss',
                                    pct=100*(1-u/v) if u and v else None))
    panel=groups(search)
    paired_table=[];performance=[]
    by={(r['tag'],r['arm']):r for r in runrows}
    for name,tags in panel.items():
        for a,ref in [('A','Base'),('B','Base'),('C','Base'),('D','Base'),('D','C'),('C','A'),('C','B')]:
            r=paired(energy_map[a],energy_map[ref],tags)
            def diff(k,func=lambda x:x):
                return sum(func(search[t][a][k])!=func(search[t][ref][k]) for t in tags)
            paired_table.append(dict(panel=name,arm=a,reference=ref,**r,menu_changed=diff('local_hash'),
                         nominations_changed=diff('picks',set),winner_changed=diff('winner')))
        for a in ARMS:
            rr=[by[t,a] for t in tags]
            fields=['safe','proven_infeasible','invalid_history','no_safe_schedule_found']
            sums=['quota','prefixes','local_trials','edges','cut','full_checks','screened','seeds','tuned','certs','timeout']
            performance.append(dict(panel=name,arm=a,n=len(tags),**{k:sum(z['status']==k for z in rr) for k in fields},
                        **{k:sum(z[k] for z in rr) for k in sums},max_checks=max(z['full_checks'] for z in rr),max_certs=max(z['certs'] for z in rr)))
    if partial:
        print(len(search),'base vs original',len(reproduction),'max err',max(r['abs_error_J'] for r in reproduction))
        for r in paired_table:
            if r['panel'] in ('old_primary','new_primary','old_long','new_long','old_thermal','new_primary_K4','old_primary_K4') and r['arm'] in ('C','D') and r['reference'] in ('Base','C'):
                print(*[r.get(k) for k in ['panel','arm','reference','n','safe','gained','lost','paired','mean_pct','win','tie','loss']])
        return
    assert len(reproduction)==532 and len(runrows)==4310
    save('comparison',table);save('records',runrows);save('reproduction',reproduction)
    save('paired',paired_table);save('effort',performance);save('changes',changed)
    literature(energy_map,panel['old_primary'])
    supplement(energy_map,panel,status)


def literature(energy_map,tags):
    old=read(PREV/'tables/comparison.csv')
    refs=['Zhou','Li','CAserial','niknafs']
    assert set(tags)=={r['tag'] for r in old}
    for r in old:
        assert abs((energy_map['Base'][r['tag']] or 0)-float(r['MP'] or 0))<EPS
    ext={a:{r['tag']:float(r[a]) if r[a] else None for r in old} for a in refs}
    fixed=[t for t in tags if all(m[t] for m in chain(ext.values(),energy_map.values()))]
    ans=[]
    for a,m in energy_map.items():
        common=[t for t in tags if m[t] and all(r[t] for r in ext.values())]
        for ref in refs:
            for scope,chosen in [('paired',tags),('common_4plus1',common),('fixed_across_9',fixed)]:
                ans.append(dict(scope=scope,arm=a,reference=ref,**paired(m,ext[ref],chosen)))
    save('literature',ans)


def supplement(M,panel,status):
    probe={r['tag']:r for r in read(T/'probe.csv')}
    repair={r['tag']:r for r in read(T/'rescue.csv')}
    assert len(probe)==120
    details=[];totals=[]
    extra=M['C'].copy()
    for t,r in repair.items():
        assert not extra[t]
        if r['winner']:
            assert t in probe and probe[t]['result']=='witness' and probe[t]['winner']==r['initial']
            extra[t]=float(r['J'])
    for t,r in probe.items():
        if r['result']=='empty_relaxation':assert not any(m[t] for m in M.values())
        details.append(dict(tag=t,probe=r['result'],base_J=M['Base'][t],C_J=M['C'][t],C_status=status[t]['C'],
             rescue_attempted=int(t in repair),final_J=extra[t],seed_J=r.get('J') if t in repair else None))
    for name,tags in panel.items():
        if name not in ('old_primary','new_primary','old_primary_D2_19','new_primary_D2_19','old_primary_L2_160','new_primary_L2_160'):continue
        rr=[repair[t] for t in tags if t in repair]
        improved=[r for r in rr if r['winner']]
        totals.append(dict(panel=name,n=len(tags),Base=sum(bool(M['Base'][t]) for t in tags),C=sum(bool(M['C'][t]) for t in tags),
                  triggered=len(rr),added=len(improved),after=sum(bool(extra[t]) for t in tags),peak_states=max(int(r['peak_states']) for r in rr),
                  extra_replays=sum(int(r['replays']) for r in rr),mean_saved_vs_seed_pct=st.mean(float(r['saved_relative_to_seed_pct']) for r in improved) if improved else None,
                  probe_empty=sum(probe.get(t,{}).get('result')=='empty_relaxation' for t in tags),
                  probe_unresolved=sum(probe.get(t,{}).get('result')=='witness' and not extra[t] for t in tags)))
    save('diagnosis',details);save('supplement',totals)

if __name__=='__main__':
    check_files()
    stats('--partial' in sys.argv)

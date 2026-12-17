"""Rebuild all tables from the receipts and verified fixed-work CSVs. Standard library only."""
from pathlib import Path
import json,csv,gzip,sys,collections,itertools,statistics as st
R=Path(__file__).resolve().parents[1]
T=R/'tables'
F=json.loads((R/'check/frozen_profile.json').read_text())['confirmation']
ARMS=['legacy_wait','legacy_early','complement_wait','protected_current','order_only','slot_only','zero_price']
DIAG=['legacy_early','order_only','slot_only','protected_current','zero_price']
B=[750,1500,3000]
REF=json.loads(gzip.decompress((R/'refs/third.json.gz').read_bytes()))
OLD=json.loads((R/'refs/old4.json').read_text())
def read(name):
    with (T/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(name,rows):
    with (T/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def mean(seq):
    seq=list(seq)
    return st.mean(seq) if seq else None
def rate(j,ref):
    return (j/ref-1)*100 if j is not None and ref else None
def runrow(path):
    r=json.loads(gzip.decompress(path.read_bytes()))
    s=r['summary']; d=r['delivery']; certs=r['certificates']
    tag=s['tag']; a=s['arm']; ms=s['budget_ms']; base=REF[tag]
    assert s['jobs_hash']==base['jobs_hash']
    assert s['ontime']==(ms==0 or s['elapsed_s']<=ms/1000)
    ok=[(v['J'],k) for k,v in certs.items() if v['safe']]
    assert (s['J'],s['winner'])==min(ok,default=(None,None))
    safe=s['status']=='safe'
    assert safe==bool(ok)
    if tag=='tight':
        proof=d['diagnosis']
        assert proof['device']=='GPU' and proof['status']=='proven_infeasible'
        window=proof['first_overloaded_interval']
        tasks=window['tasks']
        assert len({q['index'] for q in tasks})==len(tasks)
        assert all(q['other_device_min_ticks']>q['deadline_tick']-2-q['cpu_ready_tick'] for q in tasks)
        assert all(q['cpu_ready_tick']>=window['start'] and q['deadline_tick']-2<=window['end'] for q in tasks)
        assert sum(q['fastest_required_device_ticks'] for q in tasks)==window['demand']==212
        assert window['end']-window['start']==window['capacity']==175<window['demand']
    assert s['certs']==len(certs)<=24 and s['checks']<=384
    assert len(s['picks'])==len(set(s['picks']))<=4 and set(s['picks'])<=set(s['seeds'])
    assert len(s['seeds'])<=20 and len(s['tuned'])==len(s['picks'])
    search=d['search'] or {}
    events=search.get('events',[])
    assert [e['id'] for e in events]==list(certs)
    pool=search.get('pool_keys',[])
    if ms and pool:
        assert pool==base['seeds']
    if s['seeds']:assert s['seeds'][0]==base['seeds'][0]
    passed=safe and s['ontime']
    gap=rate(s['J'],base['J'])
    decisions=search.get('decisions',[])
    retimes=[q for q in decisions if q.get('lane')]
    first=retimes[0] if retimes else {}
    near=next((e['t'] for e in events if certs[e['id']]['safe'] and certs[e['id']]['J']<=1.01*base['J']+1e-7),None)
    return dict(tag=tag,arm=a,budget_ms=ms,rep=s['rep'],status=s['status'],winner=s['winner'],
                elapsed_s=s['elapsed_s'],ontime=int(s['ontime']),overrun_s=max(0,s['elapsed_s']-ms/1000) if ms else 0,
                returned_safe=int(passed),J=s['J'],ref_J=base['J'],gap_pct=gap,upper_C=s['upper_C'],
                hit01=int(passed and gap<=0.1+1e-8),hit025=int(passed and gap<=0.25+1e-8),
                hit1=int(passed and gap<=1+1e-8),hit2=int(passed and gap<=2+1e-8),
                exact=int(passed and s['winner']==base['winner']),
                first_safe_s=s['first_safe_s'],first_near_s=near,
                checks=s['checks'],certs=s['certs'],seeds=len(s['seeds']),tuning=len(s['picks']),
                pool_s=decisions[0]['t'] if decisions else None,first_action=first.get('action'),
                first_rank=1+pool.index(s['picks'][0]) if s['picks'] else None,
                first_tune_est_s=first.get('estimate_s'),first_tune_s=first.get('actual_s'),
                final_tune_est_s=retimes[-1]['estimate_s'] if retimes else None,
                final_tune_s=retimes[-1]['actual_s'] if retimes else None,
                stop_reason=search.get('stop_reason'),late_certificates=search.get('counts',{}).get('late_certificates',0))
def grouped(rows,keys):
    groups=collections.defaultdict(list)
    for r in rows:groups[tuple(r[k] for k in keys)].append(r)
    return groups
def stats(rows,aggregate=False):
    result=[]
    for key,g in grouped(rows,['arm'] if aggregate else ['arm','budget_ms']).items():
        a,b=key if not aggregate else (key[0],0)
        out=dict(arm=a,budget_ms=b,n=len(g),safe=sum(r['status']=='safe' for r in g),
                 overruns=sum(1-r['ontime'] for r in g),late_safe=sum(r['status']=='safe' and not r['ontime'] for r in g),
                 near_before_stop=sum(r['first_near_s'] is not None and r['first_near_s']<=r['budget_ms']/1000 for r in g))
        for k in ('returned_safe','hit01','hit025','hit1','hit2','exact'):
            out[k]=sum(r[k] for r in g)
        gaps=[r['gap_pct'] for r in g if r['returned_safe']]
        out.update(mean_gap_if_returned_pct=mean(gaps),worst_gap_if_returned_pct=max(gaps,default=None),
                   avg_tunes=mean(r['tuning'] for r in g),avg_seeds=mean(r['seeds'] for r in g))
        result.append(out)
    return result
def fixed():
    acc=[]
    for name,expected in [('equalwork',6),('extension',98)]:
        rows=read(name+'.csv')
        assert len(rows)==expected*25
        seen=set()
        for r in rows:
            tag=r['tag'];tok=(tag,r['arm'],int(r['n']))
            assert tok not in seen;seen.add(tok)
            assert (tag in F['holdout'])==(name=='equalwork')
            assert float(r['ref_J'])==REF[tag]['J']
            assert int(r['actual_n'])==min(int(r['n']),len(REF[tag]['seeds']))
            if r['winner']:
                assert float(r['upper_C'])<=float(r['limit_C']) and abs(float(r['gap_pct'])-rate(float(r['J']),float(r['ref_J'])))<1e-8
        for (n,),block in grouped(rows,['n']).items():
            g={(r['arm'],r['tag']):r for r in block}
            for a in DIAG:
                left=[r for r in block if r['arm']==a]
                assert len(left)==expected
                for control in ('legacy_early','protected_current'):
                    pairs=[(r,g[control,r['tag']]) for r in left]
                    co=[(r,b) for r,b in pairs if r['winner'] and b['winner']]
                    diffs=[100*(float(r['J'])/float(b['J'])-1) for r,b in co]
                    acc.append(dict(panel=name,n=int(n),arm=a,vs=control,N=len(pairs),safe=sum(bool(r['winner']) for r in left),
                              hit1=sum(bool(r['winner']) and float(r['gap_pct'])<=1+1e-8 for r in left),
                              changed_pick=sum(r['pick']!=b['pick'] for r,b in pairs),
                              gained_safe=sum(bool(r['winner']) and not b['winner'] for r,b in pairs),
                              lost_safe=sum(not r['winner'] and bool(b['winner']) for r,b in pairs),
                              common=len(co),lower=sum(v< -1e-7 for v in diffs),higher=sum(v>1e-7 for v in diffs),
                              mean_delta_pct=mean(diffs),max_delta_pct=max(diffs,default=None),
                              mean_gap_if_safe_pct=mean(float(r['gap_pct']) for r in left if r['winner'])))
    write('fixed_comparison.csv',acc)
def times():
    rows=read('timing2.csv')+read('timing4.csv')
    pairs=[]
    for (t,i),g in grouped(rows,['tag','rep']).items():
        if not int(i):continue
        assert len(g)==3 and all(r['winner']==REF[t]['winner'] and float(r['J'])==REF[t]['J'] for r in g)
        a,u,b=[float(next(r for r in g if r['algorithm']==arm)['elapsed_s']) for arm in ('ch3','unaccelerated','ch4')]
        pairs.append(dict(tag=t,rep=i,ch3_s=a,unaccelerated_s=u,ch4_s=b,seconds_saved=a-b,
                          reduction_pct=100*(1-b/a),paired_effect_pct=100*(1-b/u)))
    assert len(pairs)==12
    write('paired_time.csv',pairs)
def main():
    audit=read('audit.csv');reg=read('regression.csv')
    assert len(reg)==109 and all(r['match']=='1' for r in reg)
    assert len(audit)==403 and all(r['result'] in ('verified','no_winner') for r in audit)
    assert set(REF)==set(OLD)
    rows=[runrow(p) for p in sorted((R/'out').glob('*.json.gz'))]
    assert len(rows)==403
    full=[r for r in rows if not r['budget_ms']]
    old=[]
    for r in full:
        t=r['tag'];v=OLD[t]
        assert v['jobs_hash']==REF[t]['jobs_hash'] and r['status']==v['status']
        old.append(dict(tag=t,status=r['status'],winner=r['winner'],old_winner=v['winner'],same_winner=int(r['winner']==v['winner']),
                        J=r['J'],old_J=v['J'],delta_pct=rate(r['J'],v['J'])))
    write('vs_old4.csv',old)
    soft=[r for r in rows if r['budget_ms']]
    assert set((r['arm'],r['tag'],r['budget_ms'],r['rep']) for r in soft)==set(itertools.product(ARMS,F['holdout']+F['failure_control'],B,[1,2]))
    write('soft.csv',soft)
    pos=[r for r in soft if r['tag'] in F['holdout']]
    neg=[r for r in soft if r['tag'] in F['failure_control']]
    assert len(neg)==42 and all(r['status']=='proven_infeasible' for r in neg)
    write('soft_summary.csv',sorted(stats(pos),key=lambda r:(r['budget_ms'],ARMS.index(r['arm']))))
    write('soft_aggregate.csv',stats(pos,True))
    pairs=[]
    for a in ARMS:
        for b in ['protected_current','legacy_early','legacy_wait']:
            if a==b:continue
            for ms in [*B,0]:
                subset=[r for r in pos if not ms or r['budget_ms']==ms]
                blocks=grouped(subset,['tag','budget_ms','rep']); ds=[]
                for block in blocks.values():
                    arms={r['arm']:r for r in block}; l,r=arms[a],arms[b]
                    ds.append((l,r))
                delta=[rate(l['J'],r['J']) for l,r in ds if l['returned_safe'] and r['returned_safe']]
                pairs.append(dict(arm=a,vs=b,budget_ms=ms,N=len(ds),common=len(delta),mean_delta_pct=mean(delta),
                                  lower=sum(x< -1e-7 for x in delta),higher=sum(x>1e-7 for x in delta),
                                  extra_hits=sum(l['hit1']>r['hit1'] for l,r in ds),lost_hits=sum(l['hit1']<r['hit1'] for l,r in ds)))
    write('soft_paired.csv',pairs)
    reserve=[runrow(p) for p in sorted((R/'reserve').glob('*.json.gz'))]
    assert len(reserve)==len(read('reserve/audit.csv'))==16 and all(r['result']!='failed' for r in read('reserve/audit.csv'))
    write('reserve.csv',reserve);write('reserve_summary.csv',stats(reserve))
    fixed(); times()
    print('All checks passed. 109 complete, 294 timed, 16 diagnostic, 2600 fixed-work rows, 12 exact timing pairs.')
if __name__=='__main__':main()

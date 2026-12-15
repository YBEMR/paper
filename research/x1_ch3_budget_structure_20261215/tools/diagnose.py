"""Evidence links and mechanical tests. Run after tables.py and regression.py."""
from pathlib import Path
import sys,collections,statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *
stage_names={'budget':'budget_sensitivity','links':'linked_ablation','mapping':'mapping_representatives',
             'unified':'unified_search','nomination':'nomination_ablation','extra':'extra_controls','blind':'holdout'}
def panel_stats():
    panel={r['tag']:r['panel'] for r in readcsv(ROOT/'regression.csv')}
    out=[]
    for stage,file in stage_names.items():
        cells=collections.defaultdict(list)
        for a in readcsv(ROOT/(file+'.csv')):
            t=a['tag'];k=a['variant'];p=panel.get(t,'new_screen' if stage!='blind' else 'new_blind')
            labels=['all',p,'classes_'+a['classes']]
            if p in ['thermal','mixed_thermal']:labels+=['thermal_including_mixed']
            if p=='formal':labels+=['formal_'+a['classes']]
            if (1<int(a['distinct'])<int(a['scenes'])):labels+=['mixed_demand']
            if t in ('four_mix_4','four_mix_8','ratio6_new','hot_8','alternate_8@52.9'):labels+=['registered_mixed_sample']
            for b in labels:cells[k,b].append(a)
        for (k,b),items in sorted(cells.items()):
            common=[a for a in items if a['delta_pct']]
            worst=max(common,key=lambda a:float(a['delta_pct']),default={})
            delta=[float(a['delta_pct']) for a in common]
            lost=[a['tag'] for a in items if a['lost']=='True']
            out.append(dict(stage=stage,variant=k,panel=b,n=len(items),common=len(common),lost=len(lost),lost_cases=lost,
                status_changes=sum(a['status']!=a['baseline_status']for a in items),
                mean_pct=statistics.mean(delta) if delta else None,max_pct=max(delta,default=None),
                worst_case=worst.get('tag'),above_point25=sum(x>.25 for x in delta),
                min_pct=min(delta,default=None),schedule_changes=sum(a['unchanged_hash']=='False' for a in common),
                diagnostic_only=(k=='all_diag')))
    write('panel_summary.csv',out)
def describe(d,r):
    c=d['certificates'];trace=d['trace'][r['trace']];w=r['winner'];seeds=r['seeds']
    a={x[-1]:i for i,x in reversed(list(enumerate(trace)))if x[-1] in seeds}
    assert set(a)==set(seeds)
    assert len({c[h]['mapping']for h in r['picks']})==len(r['picks'])
    assert len(set(seeds+r['out']))==r['certs']<=r['config']['cert_cap']
    assert len(r['out'])==len(r['picks'])
    assert len(trace)==r['meta']['visited']
    assert sum(x[3] in ('failed','first','other') for x in trace)==r['meta']['replays']
    assert sum(x[3] in ('first','other') for x in trace)==r['meta']['legal']
    assert len({x[-2] for x in trace if x[3] in ('first','other')})==r['meta']['legal_maps']
    assert all(c[x]['safe']==(not c[x]['unc'] and c[x]['upper']<=d['case']['limit_C']-1.e-7) for x in [w] if x)
    if w:
        assert min((c[x]['J'],x) for x in seeds+r['out'] if c[x]['safe'])[1]==w
        z=w if w in seeds else r['picks'][r['out'].index(w)]
        pos=a[z];x=trace[pos]
        return dict(seed=z,seed_index=seeds.index(z)+1,map_id=c[z]['mapping'],source=x[0],position=pos+1,
            check=sum(y[3]!='dup' for y in trace[:pos+1]),initial_J=c[z]['J'],initial_safe=c[z]['safe'],
            refined=w!=z,final_J=c[w]['J'],winning_dp=r['picks'].index(z)+1 if w!=z else None)
    return {}
def ranks(d,r):
    seeds=r['seeds'];c=d['certificates']
    raw=sorted((s for s in seeds if c[s]['safe']),key=lambda s:(c[s]['J'],s))
    potential=sorted(raw,key=lambda s:(r['priorities'][s],s))
    recovery=sorted(seeds,key=lambda s:(c[s]['peak'],c[s]['J'],s))
    def ranking(seq):
        q={}
        for s in seq:
            m=c[s]['mapping']
            if m not in q:q[m]=len(q)+1
        return q
    def position(seq,s):return seq.index(s)+1 if s in seq else None
    records=[]
    for i,s in enumerate(seeds):
        m=c[s]['mapping'];pick=[];winner=[];tuned={};midset=set()
        for name,h in d['runs'].items():
            assert h['seeds']==seeds
            assert h['recovery']==r['recovery']
            order=recovery if h['recovery'] else raw if h['config']['nom']=='energy' else potential
            opts={}
            for seed in order:opts.setdefault(c[seed]['mapping'],seed)
            assert list(opts.values())[:h['config']['picks']]==h['picks']
            if s in h['picks']:
                pick.append(name)
                q=h['out'][h['picks'].index(s)]
                tuned[q]=c[q]['J'];midset.add(c[q]['mapping'])
                if q==h['winner']:winner.append(name)
        assert len(tuned)<=1 and midset<={m}
        q=next(iter(tuned),None)
        records.append(dict(tag=d['tag'],index=i+1,seed=s,map_id=m,seed_J=c[s]['J'],seed_safe=c[s]['safe'],
            rank_J=position(raw,s),rank_P=position(potential,s),map_rank_J=ranking(raw).get(m),map_rank_P=ranking(potential).get(m),
            potential_J=c[s]['J']-r['priorities'][s] if s in raw else None,rank_recovery=position(recovery,s)if r['recovery']else None,
            nominated=pick,wins=winner,tuned_hash=q,refined_J=tuned.get(q),refined_safe=c[q]['safe'] if q else None))
    return records
def rescues(d):
    c=d['certificates'];rows=[]
    def view(k):return d['trace'][d['runs'][k]['trace']]
    failed={x[5]:(x,j)for j,x in enumerate(view('G0'),1) if x[3]=='failed'}
    for k in ('G1','G2','G3'):
        r=d['runs'][k]
        for i,x in enumerate(view(k),1):
            mid=x[5]
            if mid in failed and x[3]=='first':
                f,j=failed[mid];p=x[-1]
                rows.append(dict(tag=d['tag'],variant=k,map_id=mid,failed_position_G0=j,failed_path=f[2],
                    failed_frequency_sha=f[4],legal_position=i,legal_path=x[2],legal_frequency_sha=x[4],seed=p,
                    certified=p in r['seeds'],safe=c[p]['safe'] if p in r['seeds'] else None,nominated=p in r['picks'],
                    won=mid==c.get(r['winner'],{}).get('mapping')))
    return rows
def run():
    panel_stats()
    rows=[];alt=[];seed=[];missing=[];verified={};same={};stats=[]
    for stage in stage_names:
        for d in obs(stage):
            t=d['tag'];base=d['runs']['C0']
            assert d['case']==cases()[t] and d['input_sha']==key(d['case'])
            if t in verified:
                assert verified[t]==(base['trace'],base['seeds'],base['picks'],base['out'],base['status'],base['winner'])
            verified[t]=(base['trace'],base['seeds'],base['picks'],base['out'],base['status'],base['winner'])
            if stage=='nomination':seed+=ranks(d,base)
            if stage=='mapping':alt+=rescues(d)
            if stage=='budget':
                if base['meta']['checks']<384:
                    for k in ['checks768','checks1536']:
                        r=d['runs'][k];assert r['trace']==base['trace'] and r['seeds']==base['seeds']
                for k in ['picks6','picks8']:
                    r=d['runs'][k];assert r['seeds']==base['seeds'] and r['picks'][:len(base['picks'])]==base['picks']
            if stage=='extra':
                v=d['runs']['U']
                assert [x[1:]for x in d['trace'][v['trace']]]==[x[1:]for x in d['trace'][base['trace']]]
                assert all(v[k]==base[k] for k in ('seeds','picks','out','winner','status'))
            if stage=='links':
                for k in ('L0','L1','L2','L3'):
                    r=d['runs'][k];q=d['trace'][r['trace']]
                    stream=[x[2]for x in q if x[0]=='free']
                    assert stream==[i[0]for i in d['ranks']['free_head'][:len(stream)]]
                    assert all(a[1]<=b[1]+1.e-9 for s in ['free','linked'] for arr in [[x for x in q if x[0]==s]]for a,b in zip(arr,arr[1:]))
                reps=d['runs']['L0']['meta']['local_reps']
                assert all(x['meta'].get('local_reps')==reps for k,x in d['runs'].items()if k.startswith('L'))
                if base['meta']['route']=='additive':
                    assert base['trace']==d['runs']['L0']['trace']
            for k,r in d['runs'].items():
                w=describe(d,r);v=r['config'];m=r['meta'];trace=d['trace'][r['trace']]
                assert v['cert_cap']==v['seeds']+v['picks'] and r['certs']<=v['cert_cap']
                assert m['checks']<=v['checks'] and m['stop']!='clock'
                if m['route']=='thermal':
                    assert m['stored']<=v['pool'] and all(x[1]<=y[1]+1e-9 for x,y in zip(trace,trace[1:]))
                if stage=='links' and k in d['ranks']['winners']:
                    p=d['ranks']['winners'][k]
                    assert w['seed']==p['seed']
                    w.update(free_rank=p['free_rank'],strict_lower_rank=p['strict_lower_rank'])
                rows.append(dict(stage=stage,tag=t,variant=k,status=r['status'],winner=r['winner'],**w,
                    certs=r['certs'],safe_of_all=sum(d['certificates'][x]['safe']for x in set(r['seeds']+r['out'])),
                    picked_indices=[r['seeds'].index(z)+1 for z in r['picks']],linked_dups=sum(x[0]=='linked' and x[3]=='dup'for x in trace),
                    free_dups=sum(x[0]=='free' and x[3]=='dup'for x in trace),free_positions=sum(x[0]=='free'for x in trace),
                    linked_positions=sum(x[0]=='linked'for x in trace),prefetched=m['leaves']-len(trace) if m['route']=='additive' else None))
                if w:same[(d['input_sha'],r['winner'])]=t
                if base['winner'] and not w:missing.append([stage,t,k])
            stats.append((stage,t,len(d['runs'])))
    write('winning_paths.csv',rows);write('mapping_rescue.csv',alt);write('seed_ranks.csv',seed)
    print('runs',len(rows),'inputs',len(verified),'unique winning schedules',len(same),'lost',missing)
    print('rescues',len(alt),'nominated',sum(r['nominated']for r in alt),'won',sum(r['won']for r in alt))
    if (ROOT/'independent_replay.csv').is_file():
        matches=readcsv(ROOT/'independent_replay.csv')
        assert set(same)=={(r['input_sha'],r['plan_hash'])for r in matches if r['status']=='safe'}
        print('all independently checked')
if __name__=='__main__':run()

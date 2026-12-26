"""Describe the first failure and independently check each post-hoc witness."""
import csv,sys,lzma,json,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ROOT,ARMS,cases,batchof,series,key,batches
from archive_three import records,write
from certify_slim import base,rv
from explain import trace
from report_three import action,read
assert not {'slim','three','solver','joiner','repair','standalone','timed'}.intersection(sys.modules)
KINDS=('half','slim_fill','special','slim_menus','trials')
def compact(x):
    return json.dumps(x,separators=(',',':'))

def misses():
    with lzma.open(ROOT/'raw/diagnostics.jsonl.xz','rt') as f:
        tests={q['tag']:q for q in map(json.loads,f)}
    hist={v['tag']:v for v in read('feasibility.csv')}
    losses={v['tag'] for v in read('losses.csv')}
    assert set(tests)==losses|{t for t,h in hist.items() if h['prior_Retry_witness']}
    assert set(tests)=={t for t,h in hist.items() if h['classification']=='feasible' and 'Three' not in h['solved_by']}
    cache={};rows=[];seen={};traces=[];checks=[];contexts={}
    for t,q in records():
        if t not in tests:continue
        c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
        u=tests[t]
        E,S,T=[q['outputs'][a]['row'] for a in ARMS]
        assert not T['winner'] and not T['initial'] and not T['after']
        assert (t in losses)==bool(E['winner'] or S['winner'])
        assert [n['n'] for n in u['menus']]==c['counts']
        assert [n['regular'] for n in u['menus']]==T['menu']
        assert [n['slim'] for n in u['menus']]==S['menu']
        empty=[i+1 for i,b in enumerate(T['menu']) if not b]
        for i in empty:
            data=u['menus'][i-1]
            context=(c['deadline_ms'],c['tail_ms'],*data['n'])
            assert contexts.setdefault(context,data)==data
        orig=seen.setdefault(key(t),t)
        m=dict(tag=t,batch=batchof[t],series=series(t),canonical=orig,relative_loss=int(t in losses),
               counts=compact(c['counts']),deadline_ms=c['deadline_ms'],status=T['status'],
               exact_solved=int(bool(E['winner'])),slim_solved=int(bool(S['winner'])),
               slim_step=action(S),slim_patch_used=sum(bool(v['chosen']) for v in S['patch']),
               local_trials_Slim=S['local'],same_menus=int(T['menu_hash']==S['menu_hash']) if not empty else None,
               three_sizes=compact(T['menu']),slim_sizes=compact(S['menu']),empty_scenes=compact(empty),
               empty_A=compact([c['counts'][i-1][0] for i in empty]),checks=T['checks'],
               beam=T.get('beam_size'),raised=None,fast_miss_scene=None,fast_miss_job=None,
               fast_miss_task=None,fast_late_ms=None,prior_Retry_witness=hist[t]['prior_Retry_witness'])
        if empty:
            assert T['status']=='empty' and T['checks']==0
            reason='empty_menu'
        else:
            assert T['status']=='timing' and not T['replay']['passed']
            src=T['replay']['source'];raised=T['replay']['raised']
            assert T['checks']==min(T['beam_size'],383)+int(raised>0)
            m['raised']=raised
            for flavor,stream in [('top',src),('fast',[7 if f<8 else 11 for f in src])]:
                _,err=trace(j.tolist(),stream,cl,rv.physics(k)[4].tolist())
                assert err and err['lateness_ms']>0
                # Upstream trace was written for two equal scenes. Generalize
                # the within-scene index to an arbitrary sequence of counts.
                err['within']=err['request']-sum(map(sum,c['counts'][:err['scene']-1]))
                assert 1<=err['within']<=sum(c['counts'][err['scene']-1])
                traces.append(dict(tag=t,path=flavor,actually_replayed=int(flavor=='top' or raised>0),**err))
            m.update(fast_miss_scene=err['scene'],fast_miss_job=err['within'],
                     fast_miss_task=err['task'],fast_late_ms=err['lateness_ms'])
            reason='screen_cap' if T['beam_size']>=384 else 'screen_exhausted'
        m['failure_stage']=reason
        for kind in KINDS:
            probe=u['tests'].get(kind)
            m[kind+'_status']=probe['status'] if probe else None
            if not probe:continue
            h=probe['winner']
            assert bool(h)==(probe['status']=='ok') and 0<=probe['checks']<=384
            assert bool(probe['local'])==(kind=='trials')
            J=upper=None
            if h:
                v=base.verify_plan(t,h,base.np.asarray(probe['plan']),probe['cert'],cache,kind)
                assert v['valid']
                J,upper=v['J'],v['upper_C']
            else:assert probe['plan'] is probe['cert'] is None
            checks.append(dict(tag=t,batch=batchof[t],canonical=orig,relative_loss=m['relative_loss'],
                       probe=kind,status=probe['status'],checks=probe['checks'],local=probe['local'],winner=h,
                       J=J,upper_C=upper))
        rows.append(m)
    assert len(rows)==len(tests)
    write('local_menus.csv',[dict(deadline_ms=k[0],tail_ms=k[1],A=k[2],B=k[3],
         **{a:v for a,v in z.items() if a!='n'}) for k,z in sorted(contexts.items())])
    write('loss_detail.csv',rows)
    write('deadline_trace.csv',traces)
    write('diagnostic_checks.csv',checks)
    groups=[]
    for g in [*batches,'nongrid950','distinct3251']:
        selected=[r for r in rows if r['batch']==g or (g=='nongrid950' and r['batch']!='grid2401') or
                  (g=='distinct3251' and r['tag']==r['canonical'])]
        for label in ('all','empty_menu','screen_cap','screen_exhausted'):
            part=[r for r in selected if label=='all' or label==r['failure_stage']]
            if not part:continue
            rel=[r for r in part if r['relative_loss']]
            data=dict(batch=g,stage=label,all_missed=len(part),lost_from_either=len(rel),
                lost_from_Exact=sum(r['exact_solved'] for r in rel),lost_from_Slim=sum(r['slim_solved'] for r in rel),
                prior_witness_only=len(part)-len(rel))
            for k in KINDS:
                tested=[r[k+'_status'] for r in rel if r[k+'_status']]
                data[k+'_tested']=len(tested)
                data[k+'_restored']=tested.count('ok')
            groups.append(data)
    write('loss_groups.csv',groups)
    print('PASS',len(rows),'misses',len(seen),'unique',len(checks),'post-hoc tests',len(cache),'distinct witnesses')

if __name__=='__main__':misses()

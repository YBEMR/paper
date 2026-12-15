"""Derive all screening tables from immutable observations, without estimating solve times."""
from pathlib import Path
import csv,sys,json,math,statistics,itertools
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'algorithm'))
from common_io import *
def write(name,rows):
    if not rows:return
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (ROOT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader()
        for row in rows:w.writerow({k:enc(x).decode() if isinstance(x,(list,dict)) else x for k,x in row.items()})
def readcsv(path):return list(csv.DictReader(Path(path).open(encoding='utf-8-sig')))
def obs(stage):
    for p in sorted((ROOT/'evidence'/stage).glob('*.json.gz')):yield unbox(p)
def energy(d,r):
    return d['certificates'][r['winner']]['J'] if r['winner'] else None
def summarize(d,k,r,base_run):
    v=r['config'];q=r['meta'];cert=d['certificates'];w=cert.get(r['winner'],{})
    a=cert.get(r['initial'],{});ref=energy(d,base_run)
    b=w.get('J')
    return dict(tag=d['tag'],classes=len(d['case']['counts'][0]),scenes=len(d['case']['counts']),
     distinct=len(set(map(tuple,d['case']['counts']))),variant=k,rule=v['kind'],checks_cap=v['checks'],
     pool_cap=v['pool'] if q['route']!='additive' else None,seed_cap=v['seeds'],pick_cap=v['picks'],
     cert_cap=v['cert_cap'],keep=v['keep'] if q['route']=='additive' or v['kind']=='C3' else None,nom=v['nom'],
     route=q['route'],reason=q['stop'],generated_complete=q.get('leaves'),children=q.get('children'),consumed=q.get('visited'),
     duplicate_coord=q.get('dup'),checks=q.get('checks'),unique_clocks=q.get('unique_clocks'),replays=q.get('replays'),
     legal=q.get('legal'),visited_maps=q.get('maps'),legal_maps=q.get('legal_maps'),rescued_maps=q.get('salvaged'),
     linked_checks=q.get('linked_checked'),linked_seeds=q.get('linked_seeds'),seeds=len(r['seeds']),seed_maps=q.get('seed_maps'),
     safe_seeds=sum(cert[z]['safe'] for z in r['seeds']),hot_recovery=r['recovery'],dp=len(r['picks']),
     certs=r['certs'],evaluations_including_trace=r['certs']+len(r['picks']),
     distinct_new_cert_executions=r['new_cert'],new_dp_executions=r['new_dp'],
     status=r['status'],winner=r['winner'],mapping=w.get('mapping'),seed_min_J=a.get('J'),J=b,
     event_C=w.get('event_peak_C'),sample_C=w.get('peak'),upper_C=w.get('upper'),Tmax=d['case'].get('limit_C'),
     baseline_status=base_run['status'],baseline_J=ref,delta_pct=100*(b/ref-1) if b and ref else None,
     lost=bool(ref and not b),unchanged_hash=r['winner']==base_run['winner'] if b else None,
     seed_list_sha=key(r['seeds']),pick_list_sha=key(r['picks']),trace_sha=r['trace'],verified_original=r.get('reference_equal'),
     input_sha=d['input_sha'],calendar_sha=d['jobs_hash'],retained=q.get('stored'),timing_mode=r['timing'],first_safe_s=r['first_safe_s'],elapsed_s=r['elapsed_s'],**r['times'])
def table(stage,filename):
    rows=[];diff=[];rank=[]
    for d in obs(stage):
        if 'C0' not in d['runs']:continue
        base_run=d['runs']['C0'];t=d['tag']
        for k,r in d['runs'].items():
            a=summarize(d,k,r,base_run)
            if stage=='links':
                if k in d['ranks']['winners']:a.update(d['ranks']['winners'][k])
                if k in ['L0','L1','L2','L3']:
                    base=d['runs']['L0' if k in ('L0','L1') else 'L2']
                    u=energy(d,base);a.update(vs_linked_same_budget_pct=100*(a['J']/u-1) if u and a['J'] else None)
                if k.startswith('L'):rank.append(a)
            rows.append(a)
            c=d['certificates']
            for n,(p,j) in enumerate(zip(r['picks'],r['out']),1):
                diff.append(dict(stage=stage,tag=t,variant=k,rank=n,seed_index=r['seeds'].index(p)+1,seed=p,
                   mapping=c[p]['mapping'],seed_J=c[p]['J'],seed_safe=c[p]['safe'],forecast_J=r['priorities'].get(p),
                   priority='peak,J' if r['recovery'] else r['config']['nom'],schedule=j,refined_J=c[j]['J'],refined_safe=c[j]['safe'],
                   sample_C=c[j]['peak'],upper_C=c[j]['upper'],winner=j==r['winner']))
    write(filename,rows)
    if rank:write('free_stream_rank.csv',rank)
    return rows,diff
def audit_history():
    h=ROOT.parent/'x1_ch3_progress_20261205'
    if not h.is_dir():h=ROOT.parents[1]/'X1_ch3_freeze_20261207/research/x1_ch3_progress_20261205'
    out=[]
    for file in ['confirmation/check384_regression','confirmation/check768_regression','confirmation/screen','confirmation/combinations','freeze/four_cuts_regression','mapspace/flows','mapspace/matched_calls','compact/screen','compact/regression']:
        p=h/(file+'.csv');records=readcsv(p)
        for arm in sorted(set(z.get('arm','all') for z in records)):
            a=[z for z in records if z.get('arm','all')==arm]
            y=[float(z['increase_pct']) for z in a if z.get('increase_pct')]
            out.append(dict(source=file+'.csv',sha256=digest(p.read_bytes()),arm=arm,n=len(a),
             changed=sum(z['winner']!=z['baseline_winner']for z in a if 'baseline_winner' in z),
             reduced=sum(int(z.get('attempts')or z.get('checks')or 0)<int(z.get('baseline_attempts')or z.get('baseline_checks')or 0) for z in a),
             max_pct=max(y,default=None),min_pct=min(y,default=None),
             four_mix_8_J=next((z.get('J')or z.get('arm_J') for z in a if z.get('case')=='four_mix_8'),None)))
    write('historic_audit.csv',out)
def main():
    allrows=[];detail=[]
    for a,b in [('budget','budget_sensitivity'),('links','linked_ablation'),('mapping','mapping_representatives'),('unified','unified_search'),('nomination','nomination_ablation'),('blind','holdout'),('extra','extra_controls')]:
        r,q=table(a,b+'.csv')
        if r:
            allrows+=r;detail+=q
            print(a,len(r),'rows',len(q),'nominations',flush=True)
    write('mapping_outcomes.csv',detail)
    ref=[]
    for d in obs('reference'):
        v=d['delivery'];a=v['search'];cert=v['certificate']or {}
        ref.append(dict(tag=d['tag'],status=v['status'],winner=v['winner'],checks=a['screen_attempts'],
          screened=a['screened'],picks=len(a['seeds_for_joint']),certs=a['certs'],J=cert.get('J'),upper_C=cert.get('upper'),
          initial_wall_s=d['sec'],first_safe_s=a['first_safe_clock'],**a['stage_s']))
    write('original_reproduction.csv',ref)
    audit_history()
if __name__=='__main__':main()

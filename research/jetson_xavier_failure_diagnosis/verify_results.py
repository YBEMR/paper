"""Check the archived witnesses against the frozen evaluator and original menu."""
from core import *
import core,csv,hashlib,platform
from scipy.linalg import expm
from collections import Counter
bounds={r['case']:r for r in map(json.loads,(HERE/'bounds.jsonl').read_text().splitlines())}
results={r['case']:r for r in map(json.loads,(HERE/'witnesses.jsonl').read_text().splitlines())}
assert list(bounds)==list(results)==CASES
assert len(CASES)==len(set(CASES))==16
assert all(b['lp_status']==0 for b in bounds.values())
rows=[];witness_rows=[];details={}
for key in CASES:
    model,ws,deadline=instance(key);p=phys[model];warm=np.array(HISTS[model,'Hnear'])-TEMP;core.DEADLINE=round(deadline/1000/TICK)
    b=bounds[key];r=results[key];w=r['witness'];assert r['layers_completed']==len(ws);assert not b['proof'] or w is None
    at=[a['cert'] for a in r['attempts'] if a['cert'] and 'hot_hi_C' in a['cert']];min_peak=min((max(a['hot_hi_C'],a['TTP_hi_C']) for a in at),default=None)
    # Actual timed mapping witness, separate from the relaxed LP.
    margin=None
    if w:
        rec=tuple(tuple(a) for a in w['recipe']);j=jobs(ws);who,clk=map_jobs(j,ws,rec)
        clk=clk.copy();clk[who==0]=np.concatenate([np.repeat(f,n) for f,n in w['clocks']]);cert,timing,ev,curve=certify(p,warm,j,who,clk,1,True)
        assert cert==w['certificate'] and cert['status']=='safe';margin=80-max(cert['hot_hi_C'],cert['TTP_hi_C'])
        # Independent exact augmented matrix-exponential calculation of event endpoints and energy.
        K,C,g=model_inputs(model); cache={}; x=warm.copy(); ej=0.;mx=float(np.max(x[OBS]+TEMP));delta=0.;maxerr=0.
        for i,(a,z) in enumerate(zip(ev[0][:-1],ev[0][1:])):
            q=ev[1][i]; mode=int(ev[2][i]); ticks=int(z-a);k=(ticks,mode,tuple(np.round(q,12)));M=cache.get(k)
            if M is None:
                kk=K.copy();kk[1,1]-=BETA[mode];G=np.zeros((10,10));G[:8,:8]=-kk/C[:,None];G[:8,9]=q/C;G[8,1]=BETA[mode];G[8,9]=q.sum()+.3;M=expm(G*ticks*TICK);cache[k]=M
            v=M@np.r_[x,ej,1.];x,ej=v[:8],float(v[8]);mx=max(mx,float(np.max(x[OBS]+TEMP)));maxerr=max(maxerr,float(np.max(np.abs(x-curve[i+1]))))
        delta=abs(ej-cert['energy_J']);assert maxerr<1e-7 and delta<1e-7
        for n,a in dict.fromkeys(zip(ws,rec)):
            f,qa,qb=a;aa=np.array([qa,qb]);gload=float((np.asarray(n)-aa)@GPU[:,f]*TICK);dload=float(aa@DLA*TICK)
            orig=tuple(a) in {v.key for v in allmenus[n]};witness_rows.append({'case':key,'scene_A':n[0],'scene_B':n[1],'clock_MHz':(900,1377)[f],'A_DLA':qa,'B_DLA':qb,'GPU_load_pct':100*gload,'DLA_load_pct':100*dload,'exceeds_96pct':max(gload,dload)>.96+1e-12,'in_original_menu':orig,'windows':sum((nn,aa)==(n,a) for nn,aa in zip(ws,rec))})
        details[key]={'energy_J':cert['energy_J'],'peak_hi_C':cert['hot_hi_C'],'TTP_hi_C':cert['TTP_hi_C'],'margin_C':margin,'slack_ms':cert['slack_ms'],'independent_endpoint_peak_C':mx,'independent_energy_J':ej,'max_endpoint_error_C':maxerr,'energy_error_J':delta,'event_count':len(ev[0])-1,'stage':w['stage'],'all_witness_actions_in_original_menu':all(v['in_original_menu'] for v in witness_rows if v['case']==key)}
    rows.append({'case':key,'deadline_ms':deadline,'duration_s':len(ws),'requests':sum(map(sum,ws)),'lp_dual_lower_C':b['dual_lower_C'],'lp_seconds':b['seconds'],'proved_infeasible':b['proof'],'timing_legal_route_count':len(at),'candidate_expansions':r['evaluated'],'terminal_checks':len(r['attempts']),'min_checked_peak_hi_C':min_peak,'safe_witness':bool(w),'safe_energy_J':w['certificate']['energy_J'] if w else None,'safe_hot_hi_C':w['certificate']['hot_hi_C'] if w else None,'safe_TTP_hi_C':w['certificate']['TTP_hi_C'] if w else None,'safe_margin_C':margin,'safe_slack_ms':w['certificate']['slack_ms'] if w else None,'search_seconds':r['elapsed_s'],'prepare_seconds':r['prep_s']})
def csvwrite(name,data):
    with (HERE/name).open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n');w.writeheader();w.writerows(data)
csvwrite('case_results.csv',rows);csvwrite('witness_quotas.csv',witness_rows)
# Check the original dual run hashes, historical menu and DP gates have already been asserted on import.
sha=lambda n:hashlib.sha256((HERE/n).read_bytes()).hexdigest()
check={'case_count':len(CASES),'all_cases_complete':True,'necessary_lp_solved':len(bounds),'infeasible_proved':sum(b['proof'] for b in bounds.values()),'witnesses':len(details),'unresolved':16-len(details)-sum(b['proof'] for b in bounds.values()),'lp_lower_C_range':[min(b['dual_lower_C'] for b in bounds.values()),max(b['dual_lower_C'] for b in bounds.values())],'total_candidate_expansions':sum(r['evaluated'] for r in results.values()),'total_terminal_checks':sum(len(r['attempts']) for r in results.values()),'max_primal_residual':max(b['max_primal_residual'] for b in bounds.values()),'all_witnesses_exact_replay':True,'independent_witness_checks':details,'historical_controls':controls,'dp_gate_count':len(gates),'bounds_sha256':sha('bounds.jsonl'),'witnesses_sha256':sha('witnesses.jsonl')}
(HERE/'verification.json').write_text(json.dumps(check,default=jd,indent=2)+'\n');(HERE/'environment.json').write_text(json.dumps({'python':sys.version,'numpy':np.__version__,'scipy':__import__('scipy').__version__,'numba':__import__('numba').__version__,'platform':platform.platform(),'threads':{k:os.environ.get(k) for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS')}},indent=2)+'\n')
print(json.dumps(check,default=jd,indent=2));print((HERE/'witness_quotas.csv').read_text())

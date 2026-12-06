"""Independent reconstruction of all stored schedules and direct thermal replay of maximum witness for each horizon."""
from run import *
summary=[]
for sec in (8,16):
    obj=json.loads((R/f'results_{sec}s.json').read_text());plans=json.loads((R/f'plans_{sec}s.json').read_text());records=obj['records'];count=0
    for rec in records:
        entry=(0,8) if rec['history']=='cold' else tuple(old['pair']);j,H=make_jobs(rec['rates'],.5,sec//2*10000);j=np.asarray(j)
        for meth,v in rec['methods'].items():
            plan=np.asarray(plans[v['id']]['plan'],dtype=np.int64);assert hashlib.sha256(plan.tobytes()).hexdigest()==v['id'];validate(j,plan,H,entry)
            L=ledger(j,plan,H,entry);assert abs(L[2]-v['ref'])<1e-8 and L[3]==v['switches'];count+=1
    rec=max(records,key=lambda x:(x['methods']['refdp']['J']-x['methods']['thermaldp']['J'])/x['methods']['refdp']['J']);m=rec['model'];entry=tuple(old['pair']);j,H=make_jobs(rec['rates'],.5,sec//2*10000);j=np.array(j);initial=np.array(old['initial_state_C'][m])-35;replay={}
    for tag in ['refdp','thermaldp']:
        v=rec['methods'][tag];p=np.asarray(plans[v['id']]['plan'],dtype=np.int64);L=ledger(j,p,H,entry);q=eval_plan(m,[(int(dt),tuple(x[:8]),tuple(x[8:])) for dt,x in zip(np.diff(L[0]),L[1])],initial);assert q['safe'] and abs(q['J']-v['J'])<1e-7;replay[tag]={'J':q['J'],'upper':q['upper'],'safe':q['safe']}
    summary.append({'seconds':sec,'ledger_and_timing_checks':count,'max_witness':{'rates':rec['rates'],'model':m,'history':rec['history'],'methods':replay}})
    print(summary[-1],flush=True)
write('verification.json',summary)

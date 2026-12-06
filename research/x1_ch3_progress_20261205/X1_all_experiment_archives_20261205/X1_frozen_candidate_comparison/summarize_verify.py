from benchmark import *
from statistics import mean,median
from collections import Counter
from time import perf_counter

def stats(r,base):
    both=[(x,x['methods']['Proposed'],x['methods'][base]) for x in r if x['methods']['Proposed']['safe'] and x['methods'][base]['safe']]
    gain=[100*(b['J']-a['J'])/b['J'] for _,a,b in both];hits={}
    for tol in (0.,.001):
        pairs=[];pa=pb=0
        for _,a,b in both:
            target=min(a['J'],b['J'])*(1+tol)+1e-8
            at=next((e['sec'] for e in a['trace'] if e['J']<=target),None);bt=next((e['sec'] for e in b['trace'] if e['J']<=target),None)
            pa+=at is not None;pb+=bt is not None
            if at is not None and bt is not None:pairs.append(bt/at)
        hits[str(tol)]=dict(proposed=pa,baseline=pb,both=len(pairs),median_baseline_over_proposed_time=median(pairs) if pairs else None)
    return dict(safe=sum(x['methods'][base]['safe'] for x in r),common=len(both),gain_mean=mean(gain) if gain else None,gain_median=median(gain) if gain else None,gain_max=max(gain) if gain else None,gain_min=min(gain) if gain else None,wins=sum(g>1e-7 for g in gain),ties=sum(abs(g)<=1e-7 for g in gain),losses=sum(g< -1e-7 for g in gain),wall_median=median(x['methods'][base]['wall_s'] for x in r),first_median=median(x['methods'][base]['first_s'] for x in r if x['methods'][base]['safe']),timeouts=sum(x['methods'][base]['cutoff'] for x in r),hits=hits)

def main():
    r=json.load(open(R/'records.json'));ps=json.load(open(R/'plans.json'));main=[x for x in r if x['repeat']==0];rep=[x for x in r if x['repeat']>0];assert len(main)==48 and len(rep)==24;hp,hist,details,hj,p,L=history();rows=[];maxerr=0;peak=0;minslack=100;alln=0;checks=set()
    for x in r:
        j,H=make_jobs(x['rates'],.5,WIDTH);j=np.array(j);entry=np.array((0,8) if x['history']=='cold' else hp)
        for a,b in x['methods'].items():
            if not b['safe']:continue
            p=np.array(ps[b['id']]['plan'],np.int64);assert hashlib.sha256(p.tobytes()).hexdigest()==b['id'];L=check(j,p,H,entry);assert abs(b['ref']-L[2])<1e-8 and b['switches']==L[3] and b['upper']<=80+1e-8 and b['unc']==0
            assert all(0<=e['sec']<=BUDGET+1e-9 for e in b['trace']);assert all(e['J']>f['J'] for e,f in zip(b['trace'],b['trace'][1:]));assert abs(b['trace'][-1]['J']-b['J'])<1e-8;assert b['first_s']==b['trace'][0]['sec']
            e=abs(ref_fast(j,p,H,entry)-L[2]);assert e<1e-8;maxerr=max(maxerr,e);alln+=1;peak=max(peak,b['upper']);minslack=min(minslack,b['slack_ms'])
    direct=[];sel=[]
    for x in main:
        if x['rates'] in (REG['regression'][0],REG['new_rates'][0]) and x['history']=='hot' and x['model']=='sym':sel.extend((x,a) for a in ARMS if x['methods'][a]['safe'])
    x,a=max(((x,a) for x in main for a in ARMS if x['methods'][a]['safe']),key=lambda u:u[0]['methods'][u[1]]['upper']);sel.append((x,a))
    for arm in ('CAuWS-inspired','Prediction-inspired','Ref-retime-control'):
        q=[x for x in main if x['methods']['Proposed']['safe'] and x['methods'][arm]['safe']];x=max(q,key=lambda v:abs(v['methods']['Proposed']['J']-v['methods'][arm]['J'])/v['methods'][arm]['J']);sel.extend([(x,'Proposed'),(x,arm)])
    for x,a in sel:
        b=x['methods'][a];key=(tuple(x['rates']),x['model'],x['history'],b['id']);
        if key in checks:continue
        checks.add(key);j,H=make_jobs(x['rates'],.5,WIDTH);j=np.array(j);entry=np.array((0,8) if x['history']=='cold' else hp);p=np.array(ps[b['id']]['plan'],np.int64);L=check(j,p,H,entry);ini=steady_idle(x['model'],entry) if x['history']=='cold' else hist[x['model']];segs=[(int(t),tuple(p[:8]),tuple(p[8:])) for t,p in zip(np.diff(L[0]),L[1])];z=eval_plan(x['model'],segs,ini);err=abs(z['J']-b['J']);assert z['safe'] and err<1e-7*max(1,b['J']);direct.append(dict(rates=x['rates'],model=x['model'],history=x['history'],arm=a,id=b['id'],energy_error=err,direct_upper=z['upper']))
    verification=dict(final_records_checked=alln,unique_plans=len(ps),max_reference_reconstruction_error=maxerr,peak_upper=peak,min_slack_ms=minslack,direct=direct,direct_max_error=max(v['energy_error'] for v in direct));write('verification.json',verification)
    summary={k:{a:stats(rows,a) for a in ARMS} for k,rows in [('all',main),('regression',[x for x in main if x['split']=='regression']),('new',[x for x in main if x['split']=='new-rate']),('cold',[x for x in main if x['history']=='cold']),('hot',[x for x in main if x['history']=='hot'])]}
    # compare equal-menu arms, including 3 repeated pairs per predeclared selected case
    def paired(rows):
        q=[x for x in rows if x['methods']['Proposed']['safe'] and x['methods']['Enumerative-control']['safe']];A='Proposed';B='Enumerative-control';
        return dict(pairs=len(q),identical_endpoint=sum(x['methods'][A]['id']==x['methods'][B]['id'] for x in q),max_abs_J=max(abs(x['methods'][A]['J']-x['methods'][B]['J']) for x in q),median_total_ratio=median(x['methods'][B]['wall_s']/x['methods'][A]['wall_s'] for x in q),median_menu_ratio=median(x['methods'][B]['menu_s']/x['methods'][A]['menu_s'] for x in q),median_first_ratio=median(x['methods'][B]['first_s']/x['methods'][A]['first_s'] for x in q),faster_total=sum(x['methods'][A]['wall_s']<x['methods'][B]['wall_s'] for x in q))
    summary['equal_menu_main']=paired(main);summary['equal_menu_repeats']=paired(rep);summary['checkpoint']={str(t):{a:dict(safe=sum(any(e['sec']<=t for e in x['methods'][a]['trace']) for x in main),mean_gain_common=None) for a in ARMS} for t in (.25,.5,1,2,3)}
    for t,arms in summary['checkpoint'].items():
        for a,s in arms.items():
            gains=[]
            for x in main:
                p=[e['J'] for e in x['methods']['Proposed']['trace'] if e['sec']<=float(t)];b=[e['J'] for e in x['methods'][a]['trace'] if e['sec']<=float(t)]
                if p and b:gains.append(100*(min(b)-min(p))/min(b))
            s['common']=len(gains);s['mean_gain_common']=mean(gains) if gains else None
    write('summary.json',summary);print(json.dumps({'overall':summary['all'],'equal_menu_main':summary['equal_menu_main'],'equal_menu_repeats':summary['equal_menu_repeats'],'new':summary['new'],'verification':{k:v for k,v in verification.items() if k!='direct'}},ensure_ascii=False,indent=2))
if __name__=='__main__':main()

"""Recheck hashes, legality, mapping/order, reference ledger; direct event-loop replay
on preselected short cases + long-flow incumbent and proposals."""
from adjoint import *
def main():
    rr=json.load(open('adjoint_results.json'))['records'];ps=json.load(open('plans.json'));qs=json.load(open('adjoint_plans.json'));lr=json.load(open('long_results.json'));lp=json.load(open('long_plans.json'));maxerr=0.;rechecks=0;direct=0;cached={};bounds=[]
    for ix,a in enumerate(rr+lr):
        long=ix>=len(rr)
        if long and not a['timing_legal']:continue
        j,H=make_jobs(a['rates'],.5,600000 if long else 40000);j=np.array(j);entry=np.array((0,8) if a['history']=='cold' else old['pair']);m=a['model'];ini=steady_idle(m,entry) if a['history']=='cold' else np.array(old['initial_state_C'][m])-35
        base=np.array(lp[a['base']['id']] if long else ps[a['base_id']]['plan']);src=lp if long else qs
        rows=list(a['methods'].values()) if long else [z for v in a['methods'].values() for z in v]
        if long:rows=[a['base']]+rows
        for z in rows:
            k=z['id'];p=np.array(src[k]);assert hashlib.sha256(p.tobytes()).hexdigest()==k
            assert np.array_equal(p[:,0]>=8,base[:,0]>=8)
            for u in (0,1):
                ids=np.where((base[:,0]>=8)==bool(u))[0];assert np.array_equal(ids[np.argsort(p[ids,1])],ids[np.argsort(base[ids,1])])
            ck=(k,tuple(a['rates']),tuple(entry),long)
            if ck not in cached:cached[ck]=check(j,p,H,entry)
            L=cached[ck];assert abs(L[2]-z['ref'])<1e-8
            if long or ix in [0,4,8,16,29,47]:
                tt,P,_,_=L;v=eval_plan(m,[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(tt),P)],ini);assert v['safe']==z['safe'] and abs(v['J']-z['J'])<1e-6;maxerr=max(maxerr,abs(v['J']-z['J']));bounds.append(v['upper']);direct+=1
            rechecks+=1
        # avoid retaining long ledgers and all event matrices in cache
        cached.clear()
    o=dict(rechecked_proposals_and_long_seeds=rechecks,direct_event_rechecks=direct,max_energy_error_J=maxerr,max_direct_upper_C=max(bounds));write('verification_new.json',o);print(o,flush=True)
if __name__=='__main__':main()

"""Recheck all recorded winners and retiming proposals using the direct evaluator."""
from run_equal import *
from retime import retime_dp

def brute_check():
    # Narrow finish windows; exhaustive enumeration with a nonconstant frozen trace.
    cases=[]
    for lo,hi in [(0,8),(8,12)]:
        kinds=np.array([0,0],np.int64);ready=np.array([3,240 if lo==8 else 110],np.int64)
        md=int(np.min(dur[0,lo:hi]));dead=ready+md+25;H=int(dead[-1]+10);forbid=np.zeros(H+1,np.bool_);forbid[int(ready[1]+md+3)]=True
        for thermal_on in [False,True]:
            I=np.zeros(H+1) if not thermal_on else np.cumsum(np.linspace(15,35,H+1))/10000
            I[0]=0
            z,cost=retime_dp(kinds,ready,dead,lo,H,lo,hi,forbid,I);best=np.inf;count=0
            for f,g in itertools.product(range(lo,hi),repeat=2):
                for e in range(int(ready[0]+dur[0,f]),int(dead[0]-1)):
                    s=e-dur[0,f]
                    if s<5*(f!=lo) or forbid[e]:continue
                    for h in range(int(ready[1]+dur[0,g]),int(dead[1]-1)):
                        t=h-dur[0,g]
                        if t<e+5*(f!=g) or forbid[h]:continue
                        B=lambda k,l,r:idle[k]*(r-l)/10000+ib[k]*(I[r]-I[l])
                        A=lambda k,l,r:(idle[k]+act[0,k])*(r-l)/10000+bs[0,k]*(I[r]-I[l])
                        val=B(lo,0,s)+.000375*(lo!=f)+A(f,s,e)+B(f,e,t)+.000375*(f!=g)+A(g,t,h)+B(g,h,H)
                        best=min(best,val);count+=1
            assert count>0 and abs(cost-best)<1e-11,(lo,thermal_on,cost,best,count)
            cases.append({'device':lo,'thermal':thermal_on,'enumerated':count,'DP_cost':cost,'brute_cost':best})
    return cases

def main():
    rr=json.load(open('results.json'))['records'];rp=json.load(open('retime_results.json'));pp=json.load(open('plans.json'));qp=json.load(open('retime_plans.json'));err=0.;peak=0.;n=0;slack=350;cache={}
    for a,b in zip(rr,rp):
        assert all(a[k]==b[k] for k in ('rates','history','model','requests'));j,H=make_jobs(a['rates'],.5,40000);j=np.array(j);entry=np.array((0,8) if a['history']=='cold' else old['pair']);m=a['model'];ini=steady_idle(m,entry) if a['history']=='cold' else np.array(old['initial_state_C'][m])-35
        base=np.array(pp[b['base_id']]['plan']);assert b['base_id']==a['methods']['Ref-ranked']['id']
        for source,rows in [(pp,a['methods']),(qp,b['methods'])]:
            for name,v in rows.items():
                assert v['safe'];k=v['id'];p=np.array(source[k]['plan'] if source is pp else source[k]);assert hashlib.sha256(p.tobytes()).hexdigest()==k;L=check(j,p,H,entry);assert abs(L[2]-v['ref'])<1e-8
                if source is qp:
                    assert np.array_equal(p[:,0]>=8,base[:,0]>=8)
                    for u in (0,1):
                        ids=np.where((base[:,0]>=8)==bool(u))[0];assert np.array_equal(ids[np.argsort(p[ids,1])],ids[np.argsort(base[ids,1])])
                key=(k,m,a['history']);
                if key not in cache:
                    t,P,*_=L;seg=[(int(d),tuple(s[:8]),tuple(s[8:])) for d,s in zip(np.diff(t),P)];cache[key]=eval_plan(m,seg,ini)
                w=cache[key];assert w['safe'] and abs(w['J']-v['J'])<1e-6,(name,k,v,w);err=max(err,abs(w['J']-v['J']));peak=max(peak,w['upper']);slack=min(slack,int(np.min(j[:,2]-p[:,2]-2)));n+=1
    br=brute_check();o=dict(verified_records=n,unique_direct_evaluations=len(cache),max_energy_error_J=err,max_direct_temperature_upper_C=peak,min_deadline_slack_ms=slack/10,tiny_exact_checks=br);write('verification.json',o);print(o,flush=True)
if __name__=='__main__':main()

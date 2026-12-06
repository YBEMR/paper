"""Prespecified three 60+60s hot sym flows, tiled archived mode sequence;
replay entire flow without reset or drain; compare one sweep on same seed.
No adjustment to inputs if seed unsafe or timing fails.
"""
from adjoint import *

def main():
    rr=json.load(open('results.json'))['records'];pp=json.load(open('plans.json'));out=[];plans={}
    for rates in ([80,120],[120,140],[140,160]):
        a=next(x for x in rr if x['rates']==rates and x['model']=='sym' and x['history']=='hot');p=np.array(pp[a['methods']['Ref-ranked']['id']]['plan']);j0,_=make_jobs(rates,.5,40000);j0=np.array(j0);entry=np.array(old['pair']);ini=np.array(old['initial_state_C']['sym'])-35;m='sym';j,H=make_jobs(rates,.5,600000);j=np.array(j);mode=np.r_[np.tile(p[j0[:,0]<40000,0],15),np.tile(p[j0[:,0]>=40000,0],15)];assert len(mode)==len(j)
        q,ok=replay(j,mode,H,entry);rec={'rates':rates,'requests':len(j),'duration_s':120,'history':'hot','model':m,'timing_legal':bool(ok)}
        if ok:
            L=check(j,q,H,entry);b,tr=evaluate(m,L,ini);k=hashlib.sha256(q.tobytes()).hexdigest();plans[k]=q;rec['base']=dict(b,id=k,ref=L[2]);rec['methods']={}
            if b['safe']:
                for arm in ['ref','frozen','adjoint']:
                    t=perf_counter();z=sweep(m,j,q,H,entry,L,tr,arm,(0,1));ZL=check(j,z,H,entry);w,_=evaluate(m,ZL,ini);kz=hashlib.sha256(z.tobytes()).hexdigest();plans[kz]=z;accept=w['safe'] and w['J']<b['J']-1e-9;rec['methods'][arm]=dict(w,id=kz,ref=ZL[2],accepted=accept,best_J=w['J'] if accept else b['J'],best_id=kz if accept else k,total_sec=perf_counter()-t,slack_ms=float(np.min(j[:,2]-z[:,2]-2)/10))
        out.append(rec);print('LONG',rec,flush=True);write('long_results.json',out);write('long_plans.json',plans)
if __name__=='__main__':main()

"""Post-comparison failure diagnosis, not included in benchmark scores/timings."""
from benchmark import *

def main():
    hp,hist,_,_,_,_=history();results=[];plans={}
    # Observed failure rate pairs: same unchanged candidate menu, exhaustive pair replay.
    for rates in ([110,154],[154,110]):
        menus=[menu_build(r,True)[0] for r in rates];j,H=make_jobs(rates,.5,WIDTH);j=np.array(j);split=int(np.searchsorted(j[:,0],WIDTH));first=[assignment(j[:split],[q],WIDTH) for q in menus[0]];second=[assignment(j[split:],[q],WIDTH) for q in menus[1]]
        # identical to original assignment for each paired recipe; verify first/middle/last
        for i,k in [(0,0),(len(first)//2,len(second)//2),(len(first)-1,len(second)-1)]:assert np.array_equal(np.r_[first[i],second[k]],assignment(j,[menus[0][i],menus[1][k]],WIDTH))
        ranked=sorted((avg(x)[0].sum()+avg(y)[0].sum()+.6,i,k) for i,x in enumerate(menus[0]) for k,y in enumerate(menus[1]))
        for label in ('cold','hot'):
            entry=np.array((0,8) if label=='cold' else hp);cand=[];counts=[]
            for i,r in enumerate(rates):
                jj,HH=make_jobs([r],.5,WIDTH);jj=np.array(jj);counts.append(sum(replay(jj,assignment(jj,[q],WIDTH),HH,entry)[1] for q in menus[i]))
            for rank,(_,i,k) in enumerate(ranked,1):
                p,ok=replay(j,np.r_[first[i],second[k]],H,entry)
                if ok:cand.append((rank,ref_fast(j,p,H,entry),p))
            out=dict(rates=rates,history=label,menus=list(map(len,menus)),isolated_four_second_legal=counts,pairs=len(ranked),legal=len(cand),first_legal_rank=cand[0][0] if cand else None,models={})
            # Evaluate up to 12 lowest reference-energy legal full pairs; no change to main benchmark.
            for m in models:
                ini=steady_idle(m,entry) if label=='cold' else hist[m];v=[]
                for rank,e,p in sorted(cand,key=lambda z:(z[1],z[0]))[:12]:
                    L=check(j,p,H,entry);w,tr=evaluate(m,L,ini)
                    if w['safe']:v.append((w['J'],rank,p,w))
                if v:
                    E,rk,p,w=min(v,key=lambda z:(z[0],z[1]));id=hashlib.sha256(p.tobytes()).hexdigest();plans[id]=p;out['models'][m]=dict(w,rank=rk,id=id)
                else:out['models'][m]={'safe':False}
            results.append(out);print(out,flush=True);write('failure_diagnosis.json',results);write('diagnosis_plans.json',plans)
if __name__=='__main__':main()

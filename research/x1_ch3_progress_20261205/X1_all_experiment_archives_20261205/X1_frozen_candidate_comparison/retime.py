"""Fixed mapping and per-device order, variable completion-time DP, 0.1ms grid.
One coordinate sweep G then D. Other-device immediate post completions fixed in each DP.
Reference or frozen thermal costs. Full continuous certificate required for acceptance.
"""
from run_equal import *
@njit
def retime_dp(kinds,ready,dead,entry,H,lo,hi,forbidden,I):
    n=len(kinds);nf=hi-lo;B=351
    starts=np.empty(n,np.int64);widths=np.empty(n,np.int64)
    for i in range(n):
        starts[i]=ready[i]+np.min(dur[kinds[i],lo:hi]);widths[i]=min(dead[i]-2,H-2)-starts[i]+1
        assert 0<widths[i]<=B
    back=np.full((n,B,nf),-1,np.int16);bf=np.full((n,B,nf),-1,np.int8)
    oldv=np.full((B,nf),np.inf)
    for i in range(n):
        base=starts[i];k=kinds[i];v=np.full((B,nf),np.inf)
        # Prefix minimum of previous DP minus idle integral at previous completion.
        pref=np.full((B,nf),np.inf);arg=np.full((B,nf),-1,np.int16)
        if i>0:
            for o in range(nf):
                oldf=o+lo;best=np.inf;bestidx=-1
                for z in range(widths[i-1]):
                    ee=starts[i-1]+z;val=oldv[z,o]-idle[oldf]*ee/10000-ib[oldf]*I[ee]
                    if val<best:best=val;bestidx=z
                    pref[z,o]=best;arg[z,o]=bestidx
        for z in range(widths[i]):
            e=base+z
            if forbidden[e]:continue
            for f in range(lo,hi):
                s=e-dur[k,f]
                if s<ready[i]:continue
                best=np.inf;bi=-1;of=-1
                if i==0:
                    sw=5*(entry!=f)
                    if s>=sw:
                        best=idle[entry]*s/10000+ib[entry]*I[s]+.000375*(entry!=f);of=entry-lo
                else:
                    for o in range(nf):
                        prevf=lo+o;sw=5*(prevf!=f);last=min(widths[i-1]-1,s-sw-starts[i-1])
                        if last<0:continue
                        val=pref[last,o]+idle[prevf]*s/10000+ib[prevf]*I[s]+.000375*(prevf!=f)
                        if val<best:best=val;bi=arg[last,o];of=o
                if np.isfinite(best):
                    v[z,f-lo]=best+(idle[f]+act[k,f])*(e-s)/10000+bs[k,f]*(I[e]-I[s]);back[i,z,f-lo]=bi;bf[i,z,f-lo]=of
        oldv=v
    best=np.inf;bz=-1;of=-1
    for z in range(widths[-1]):
        e=starts[-1]+z
        for f in range(lo,hi):
            val=oldv[z,f-lo]+idle[f]*(H-e)/10000+ib[f]*(I[H]-I[e]);
            if val<best:best=val;bz=z;of=f-lo
    assert np.isfinite(best)
    out=np.empty((n,2),np.int64)
    for i in range(n-1,-1,-1):
        out[i,0]=of+lo;out[i,1]=starts[i]+bz;z=back[i,bz,of];of=bf[i,bz,of];bz=z
    return out,best

def retime(j,p,H,entry,L,tr=None):
    q=p.copy();I=np.zeros((H+1,2))
    if tr is not None:
        dense=np.arange(H+1);tt=L[0]
        for u in range(2):
            temp=np.interp(dense,tt,tr[:,u+1]);I[1:,u]=np.cumsum(.5*(temp[:-1]+temp[1:])/10000)
    for u,(lo,hi) in enumerate([(0,8),(8,12)]):
        ids=np.where((q[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(q[ids,1])];other=q[(q[:,0]>=8)!=bool(u),2];forbidden=np.zeros(H+1,np.bool_)
        if len(other):
            for x in (-1,0,1):forbidden[other+x]=True
        if not len(ids):continue
        z,cost=retime_dp(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,forbidden,I[:,u].copy());q[ids,0]=z[:,0];q[ids,2]=z[:,1];q[ids,1]=z[:,1]-dur[j[ids,1],z[:,0]]
        validate(j,q,H,entry)
    return q

def main():
    src=json.load(open('results.json'));ps=json.load(open('plans.json'));records=[];plans={};refcache={}
    for a in src['records']:
        j,H=make_jobs(a['rates'],.5,40000);j=np.array(j);entry=np.array((0,8) if a['history']=='cold' else old['pair']);m=a['model'];ini=steady_idle(m,entry) if a['history']=='cold' else np.array(old['initial_state_C'][m])-35;v=a['methods']['Ref-ranked'];p=np.array(ps[v['id']]['plan']);L=check(j,p,H,entry);base,tr=evaluate(m,L,ini);assert base['safe'] and abs(base['J']-v['J'])<1e-6
        # Reference retiming has the same legal domain; retain safe incumbent if proposal not improving.
        t=perf_counter();q=refcache.get(v['id']);cached=q is not None
        if q is None:q=retime(j,p,H,entry,L);refcache[v['id']]=q
        dt=perf_counter()-t;QL=check(j,q,H,entry);assert QL[2]<=L[2]+1e-8;ref,rtr=evaluate(m,QL,ini)
        t=perf_counter();z=retime(j,p,H,entry,L,tr);ts=perf_counter()-t;ZL=check(j,z,H,entry);th,ttr=evaluate(m,ZL,ini)
        rec={k:a[k] for k in ('rates','history','model','requests')};rec['base_J']=base['J'];rec['base_id']=v['id'];rec['methods']={}
        for name,prop,pl,led,secs in [('ref-retime',ref,q,QL,dt),('thermal-retime',th,z,ZL,ts)]:
            k=hashlib.sha256(pl.tobytes()).hexdigest();plans[k]=pl;rec['methods'][name]=dict(prop,id=k,ref=led[2],sec=secs,ref_reuse=cached if name=='ref-retime' else False,accepted_J=min(prop['J'],base['J']) if prop['safe'] else base['J'],changed_completions=int(np.sum(pl[:,2]!=p[:,2])),changed_freq=int(np.sum(pl[:,0]!=p[:,0])),slack_ms=float(np.min(j[:,2]-pl[:,2]-2)/10));assert np.array_equal(pl[:,0]>=8,p[:,0]>=8)
        records.append(rec);print('RETIME',rec['rates'],rec['history'],rec['model'],base['J'],[(k,v['safe'],v['J']) for k,v in rec['methods'].items()],flush=True)
        write('retime_results.json',records);write('retime_plans.json',plans)
    print('DONE',len(records),flush=True)
if __name__=='__main__':main()

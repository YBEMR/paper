"""Tight-deadline diagnostic: jointly branch on routing and OPP before a frozen sweep."""
from tight import source_path,CFG,OUT,save,f,x,px,np,njit,gzip,json

@njit
def beam(j,H,entry,temp,beta,width,queue_price,dur,act,bs,idle,ib):
    n=len(j);cost=np.full(width,np.inf);cost[0]=0.
    free=np.zeros((width,2),np.int64);clock=np.empty((width,2),np.int64);clock[:,:]=entry
    posts=np.full((width,16),-1000,np.int64)
    parents=np.full((n,width),-1,np.int64);modes=np.zeros((n,width),np.int64)
    starts=np.zeros((n,width),np.int64);size=1
    # Full-horizon idle at the minimum OPP is a common constant. Charge only excess.
    idle_w=idle.copy()
    for f0 in range(12):idle_w[f0]+=beta*ib[f0]*temp[int(f0>=8)]
    for i in range(n):
        k=j[i,1];ready=j[i,4];dead=j[i,2]-2
        scores=np.full(size*12,np.inf);values=np.zeros(size*12)
        times=np.zeros(size*12,np.int64)
        for a in range(size):
            for mode in range(12):
                u=int(mode>=8);old=clock[a,u];sw=int(mode!=old)
                s=max(ready,free[a,u]+5*sw);dd=dur[k,mode]
                while s+dd<=dead:
                    collision=False
                    for v in posts[a]:
                        if abs(v-(s+dd))<=1:collision=True;break
                    if not collision:break
                    s+=1
                end=s+dd
                if end>dead:continue
                idx=a*12+mode
                base=idle_w[8*u]
                values[idx]=cost[a]+((idle_w[old]-base)*(s-free[a,u])+3.75*sw+
                    (idle[mode]+act[k,mode]+beta*bs[k,mode]*temp[u]-base)*dd)/10000
                # Rank by committed energy plus backlog past this release; never charge it to the certificate.
                backlog=max(0,end-ready)+max(0,free[a,1-u]-ready)
                scores[idx]=values[idx]+queue_price*backlog/10000
                times[idx]=s
        newfree=free.copy();newclock=clock.copy();newposts=posts.copy()
        newcost=np.full(width,np.inf);count=0
        # Hash exact capped recent post state plus both clocks and finish times.
        seen=set()
        for idx in np.argsort(scores):
            if not np.isfinite(scores[idx]):break
            a=idx//12;mode=idx%12;u=int(mode>=8);s=times[idx];end=s+dur[k,mode]
            left=end if u==0 else free[a,0];right=end if u==1 else free[a,1]
            cg=mode if u==0 else clock[a,0];cd=mode if u==1 else clock[a,1]
            # This dominance approximation discards some histories. Replay checks the selected path.
            key=(max(ready,left),max(ready,right),cg,cd)
            if key in seen:continue
            seen.add(key)
            newcost[count]=values[idx];newfree[count]=free[a];newfree[count,u]=end
            newclock[count]=clock[a];newclock[count,u]=mode
            newposts[count,:15]=posts[a,1:];newposts[count,15]=end
            parents[i,count]=a;modes[i,count]=mode;starts[i,count]=s
            count+=1
            if count==width:break
        if count==0:return np.empty((0,3),np.int64)
        cost=newcost;free=newfree;clock=newclock;posts=newposts;size=count
    for a in range(size):
        for u in range(2):
            cost[a]+=(idle_w[clock[a,u]]-idle_w[8*u])*(H-free[a,u])/10000
    a=np.argmin(cost[:size]);p=np.empty((n,3),np.int64)
    for i in range(n-1,-1,-1):
        mode=modes[i,a];s=starts[i,a];p[i]=np.array([mode,s,s+dur[j[i,1],mode]]);a=parents[i,a]
    return p

def run(cid):
    r=json.loads(gzip.decompress(source_path(cid).read_bytes()))
    case=r["case"];plant,entry,ini,h,j,H=f.setup(case)
    frozen=r["methods"]["Proposed"]["winner"];original=np.array(r["plans"][frozen])
    L=x.cm.ledger(j,original,H,entry);v,tr=x.cm.evaluate(case["plant"],L,ini)
    assert abs(v["J"]-r["certificates"][frozen]["J"])<1e-7
    temp=np.average((tr[:-1,1:3]+tr[1:,1:3])/2,axis=0,weights=np.diff(L[0]))
    trials=[];plans={};split=case["scene_s"]*10000
    def cert(p):
        x.cm.validate(j,p,H,entry);z=x.cm.ledger(j,p,H,entry)
        v,tr=x.cm.evaluate(case["plant"],z,ini);key=x.schedule_hash(p)
        v.update(id=key,switches=z[3],min_slack_ms=float(min(j[:,2]-p[:,2]-2)/10),
                 changed_mapping=int(np.sum((original[:,0]>=8)!=(p[:,0]>=8))),
                 scene_dla=[[int(np.sum((j[:,0]//split==s)&(j[:,1]==k)&(p[:,0]>=8))) for k in (0,1)] for s in (0,1)])
        plans[key]=p
        return v,z,tr
    for price in (.0,.5,2.,6.,16.):
        p=beam(j,H,entry,temp,plant.beta,48,price,px.dur,px.act,px.bs,px.idle,px.ib)
        row=dict(queue_price_W=price,width=48);trials.append(row)
        if not len(p):continue
        q,ok=x.cm.replay(j,p[:,0],H,entry);assert ok and np.array_equal(q,p)
        a,L,tr=cert(p);row["raw"]=a
        b,_,_=cert(x.retime(j,p,H,entry,L,tr*plant.beta));row["joint"]=b
    save("beam_"+cid,dict(case=case,jobs_hash=x.schedule_hash(j),source_J=v["J"],trials=trials,plans=plans))
    print(cid,[(t["queue_price_W"],round(t["joint"]["J"],4) if "joint" in t else None) for t in trials],flush=True)
if __name__=="__main__":
    for cid in CFG["tight_cases"]:run(cid)

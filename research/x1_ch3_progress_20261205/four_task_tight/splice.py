"""Check whether the two scenes favour different allocation/clock trajectories."""
from tight import source_path,CFG,OUT,save,f,x,px,np,gzip,json,itertools

def run(cid):
    src=json.loads(gzip.decompress(source_path(cid).read_bytes()))
    c=src["case"];plant,entry,ini,h,j,H=f.setup(c)
    boundary=c["scene_s"]*10000;idx=np.searchsorted(j[:,0],boundary)
    # The archive winners, best and alternate category-clock proposals, and all beam trajectories.
    pool={v["winner"]:src["plans"][v["winner"]] for v in src["methods"].values() if v["winner"]}
    for phase in ("tight","beam"):
        d=json.loads(gzip.decompress((OUT/(phase+"_"+cid+".json.gz")).read_bytes()))
        pool.update(d["plans"])
    pieces=[[],[]]
    for key,raw in pool.items():
        p=np.array(raw);L=x.cm.ledger(j,p,H,entry);cert,tr=x.cm.evaluate(c["plant"],L,ini)
        if not cert["safe"]:continue
        z=np.r_[ini,1.,0.]
        for t,t1,row in zip(L[0][:-1],L[0][1:],L[1]):
            if t>=boundary:break
            z=plant.mat(c["plant"],tuple(row[:8]),tuple(row[8:]),min(t1,boundary)-t)[0]@z
        for s,(energy,pp) in enumerate([(z[9],p[:idx]),(cert["J"]-z[9],p[idx:])]):
            pieces[s].append((float(energy),key,x.schedule_hash(pp)))
    short=[]
    for piece in pieces:
        seen=set();selected=[]
        for e,k,sig in sorted(piece):
            if sig in seen:continue
            seen.add(sig);selected.append((e,k))
            if len(selected)==8:break
        short.append(selected)
    trials=[];plans={};seen=set();n_mismatch=0
    for _,a,b in sorted((e+v,a,b) for (e,a),(v,b) in itertools.product(*short) if a!=b):
        p=np.r_[np.array(pool[a])[:idx],np.array(pool[b])[idx:]]
        if x.schedule_hash(p) in pool or x.schedule_hash(p) in seen:continue
        seen.add(x.schedule_hash(p))
        # A switch, a late in-flight task or post conflict can invalidate a seam.
        try:x.cm.validate(j,p,H,entry)
        except AssertionError:
            n_mismatch+=1
            p,ok=x.cm.replay(j,p[:,0],H,entry)
            if not ok:continue
            source="replay"
        else:source="direct"
        def cert(plan):
            x.cm.validate(j,plan,H,entry);L=x.cm.ledger(j,plan,H,entry)
            v,tr=x.cm.evaluate(c["plant"],L,ini);key=x.schedule_hash(plan)
            v.update(id=key,switches=L[3],min_slack_ms=float(min(j[:,2]-plan[:,2]-2)/10))
            plans[key]=plan
            return v,L,tr
        v,L,tr=cert(p)
        w,_,_=cert(x.retime(j,p,H,entry,L,tr*plant.beta))
        trials.append(dict(prefix=a,suffix=b,construction=source,raw=v,joint=w))
        if len(trials)==8:break
    save("splice_"+cid,dict(case=c,jobs_hash=src["jobs_hash"],pool_size=len(pool),seam_conflicts=n_mismatch,
         trials=trials,plans=plans))
    print(cid,min((z[t]["J"] for z in trials for t in ("raw","joint") if z[t]["safe"]),default=None),flush=True)

if __name__=="__main__":
    for cid in CFG["tight_cases"]:run(cid)

"""No search. Independent matrix exponential and infinity bound on saved final schedules."""
import sys,base64,math,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from plans import *
sys.path.insert(0,str(ROOT))
from algorithm.algorithm import _worker


def check(group,extra=None):
    engine=_worker()
    import numpy as np, four, formal, platform_x1 as x, functools
    from scipy.linalg import expm
    cases=data(ALG/"cases.json")
    fr={r["tag"]:r for r in rows(REF/"freeze/conditions.csv")}
    plans=inventory() if extra is None else extra[0]
    ordered=collections.defaultdict(list)
    for t,a,k,w,J in (targets() if extra is None else extra[1]):
        if (fr[t]["profile"] or "two")==group:
            ordered[t].append((a,k,w,J))

    def init(c):
        x.cm.limit=c.get("limit_C",80.)
        if group=="two":
            return formal.setup(c)
        plant,entry,z,h=x.plant_entry(c)
        if c["history_period"] is None:
            entry=np.array(x.cm.old["pair"])
            z=plant.idle(entry)
            h=dict(safe=bool(35+max(z[x.px.obs])<80))
        j,H=four.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
        return plant,entry,z,h,j,H
    # Prepare all two-class history states before switching to the four-class tables.
    setup={t:init(cases[t]) for t in ordered}
    active=four.activate(group) if group!="two" else None
    results=[]; cache={}; blocks={}
    for t,items in ordered.items():
        c=cases[t]
        plant,entry,ini,h,j,H=setup[t]
        if active is not None:
            plant=active
        else:
            from joint_plant import set_electrical
            set_electrical(x.VAR[c["plant"]])
        # Equal electrical/thermal parameters share exponential matrices only.
        pid=(c["plant"],group,c.get("ambient_C",35))
        limit=float(c.get("limit_C",80))
        assert x.schedule_hash(j)==fr[t]["jobs_hash"] and h["safe"],t
        keyinput=hashobj([keycase(c),fr[t]["jobs_hash"]])
        def matrix(dt,row):
            key=(pid,dt,row)
            if key not in blocks:
                r=np.array(row)
                slope=plant.beta*r[8:]
                A=np.zeros((10,10))
                A[:8,:8]=(-plant.K+np.diag(slope))/plant.C[:,None]
                A[:8,8]=(r[:8]+plant.ambient)/plant.C
                A[9,:8]=slope
                A[9,8]=r[:8].sum()+.3
                sec=dt/10000.
                fac=.5*sec*math.exp(sec*np.linalg.norm(A[:8,:8],np.inf))
                blocks[key]=expm(A*sec),A[:8],fac
            return blocks[key]
        def certify(z,u,dt,row):
            _,A,fac=matrix(dt,row)
            lo=35+max(max(z[x.px.obs]),max(u[x.px.obs]))
            hi=lo+fac*max(abs(A@z))
            if lo>limit+1e-8:return lo,hi,0
            if hi<=limit-1e-7:return lo,hi,0
            if dt<1/1024:return lo,hi,1
            mid=matrix(dt/2,row)[0]@z
            a,b,m=certify(z,mid,dt/2,row)
            d,e,n=certify(mid,u,dt/2,row)
            return max(a,d),max(b,e),m+n
        def physical(plan,w):
            assert x.schedule_hash(plan)==w
            x.cm.validate(j,plan,H,entry)
            ticks,P,*_=x.cm.ledger(j,plan,H,entry)
            z=np.r_[ini,1.,0.]
            states=[z]
            tr=[]
            for dt,row in zip(np.diff(ticks),P):
                key=tuple(row)
                M,A,fac=matrix(int(dt),key)
                z=M@z
                states.append(z)
                tr.append((A,fac))
            states=np.array(states)
            endpoints=35+states[:,x.px.obs].max(axis=1)
            ep=float(max(endpoints))
            lo=np.maximum(endpoints[1:],endpoints[:-1])
            mats,fac=zip(*tr)
            upper=lo+np.asarray(fac)*np.max(abs(np.einsum("ijk,ik->ij",np.array(mats),states[:-1])),axis=1)
            peak=ep;unc=0
            for index in np.flatnonzero(upper>limit-1e-7):
                dt=int(ticks[index+1]-ticks[index])
                pk,up,n=certify(states[index],states[index+1],dt,tuple(P[index]))
                upper[index]=up;peak=max(pk,peak);unc+=n
            high=float(max(upper))
            verdict="hot_sample" if peak>limit+1e-8 else "undecided" if unc or high>limit-1e-7 else "safe"
            return dict(verdict=verdict,event_peak_C=ep,sample_peak_C=peak,norm_upper_C=high,
                        independent_J=float(z[9]),events=len(ticks),unc=unc,
                        trace_sha256=hashlib.sha256(states[:,:8].astype("<f8").tobytes()).hexdigest())
        for a,k,w,J in items:
            item=dict(tag=t,arm=a,rep=k,full_input=keyinput,winner=w,J=J,limit_C=limit)
            if w not in plans:
                results.append(dict(item,verdict="no_plan"))
                continue
            raw,origin=plans[w]
            if (keyinput,w) not in cache:
                if isinstance(raw,str):
                    col=np.frombuffer(base64.b64decode(raw),"<u2").astype(np.int64).reshape(-1,3)
                    s=col[:,1]+j[:,0]
                    plan=np.column_stack((col[:,0],s,s+col[:,2]))
                else:
                    plan=np.asarray(raw,dtype=np.int64)
                cache[keyinput,w]=physical(plan,w)
            rec=cache[keyinput,w]
            err=abs(rec["independent_J"]-J)
            assert err<1e-6,(t,a,k,err,origin)
            results.append(dict(item,source=origin,abs_error_J=err,**rec))
    name="trajectory" if extra is None else "independent"
    write(OUT/f"{name}_{group}.csv",results)
    print(group,len(results),collections.Counter(r["verdict"] for r in results),flush=True)

if __name__=="__main__":
    if len(sys.argv)>1:
        check(sys.argv[1])
    else:
        for profile in ("two","central","dla_high","dla_low"):
            subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",__file__,profile],check=True)

"""Window search using original P1 rules on the frozen two-class X1 backend."""
import hashlib
import json
import sys
from functools import lru_cache
from pathlib import Path
from time import perf_counter
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "formal_energy"))
import formal
from formal import np, x, px
from numba import njit
from p1_rules import diverse, synthesize

CFG = json.loads((HERE/"design.json").read_text())
WINDOW = 10000
BIN = 2500


@njit
def pulse(out, left, right, origin, end, col, amount):
    a, b = max(left, origin), min(right, end)
    while a < b:
        i = (a-origin)//2500
        stop = min(b, origin+(i+1)*2500)
        out[i,col] += (stop-a)*amount
        a = stop


@njit
def moments(j, plan, origin, end, entry, idle, ib, act, slope):
    # Interval averages of the same CPU, idle, activity and switching pulses as X1.
    bins = (end-origin+2499)//2500
    sums = np.zeros((bins,16))
    clocks = entry.copy()
    free = np.zeros(2,np.int64)
    for i in range(len(plan)):
        f,s,e = plan[i]
        u = int(f>=8)
        k = j[i,1]
        col = 1+u
        pulse(sums,j[i,3],j[i,4],origin,end,0,1.3)
        pulse(sums,e,e+2,origin,end,0,.85)
        pulse(sums,s,e,origin,end,col,act[k,f])
        pulse(sums,s,e,origin,end,col+8,slope[k,f]-ib[f])
        old = clocks[u]
        if old!=f:
            pulse(sums,s-5,s,origin,end,col,.75)
            pulse(sums,s,end,origin,end,col,idle[f]-idle[old])
            pulse(sums,s,end,origin,end,col+8,ib[f]-ib[old])
        clocks[u],free[u] = f,e
    for i in range(bins):
        w = min(2500,end-origin-i*2500)
        sums[i] /= w
        sums[i,0] += .6
        sums[i,8] += .004
        sums[i,3] += .3
        sums[i,4] += .85
        for u in range(2):
            sums[i,1+u] += idle[entry[u]]
            sums[i,9+u] += ib[entry[u]]
    return sums,free,clocks


class Study:
    def __init__(self, case):
        self.case = case
        self.plant,self.entry,self.ini,self.history,self.j,self.H = formal.setup(case)
        assert self.history["safe"]
        self.edges = np.searchsorted(self.j[:,0],np.arange(2*case["scene_s"]+1)*WINDOW)
        self.cert_cache = {}
        self.dp_cache = {}
        self.frontiers = {}

    @lru_cache(maxsize=8192)
    def quotas(self, a,b,g,d,delay_g,delay_d,ordinary):
        tg,td = px.dur[:,g],px.dur[:,d]
        eg,ed = px.inc[:,g],px.inc[:,d]
        time = np.array([[delay_g+a*tg[0]+b*tg[1],-tg[0],-tg[1]],
                         [delay_d,td[0],td[1]]])/WINDOW
        xx = np.arange(a+1)
        cross = (time[1,0]-time[0,0]+(time[1,1]-time[0,1])*xx)/(time[0,2]-time[1,2])
        # Compute the exact integer Q4 centre with the native energy and coordinate tie breaks.
        num = delay_g+(a-xx)*tg[0]+b*tg[1]-delay_d-xx*td[0]
        den = tg[1]+td[1]
        X = np.tile(xx,2)
        Y = np.clip(np.r_[num//den,-((-num)//den)],0,b)
        load = np.maximum(delay_g+(a-X)*tg[0]+(b-Y)*tg[1], delay_d+X*td[0]+Y*td[1])
        energy = (a-X)*eg[0]+(b-Y)*eg[1]+X*ed[0]+Y*ed[1]
        i = np.lexsort((Y,X,energy,load))[0]
        center = int(X[i]),int(Y[i])
        # The two X1 profiles have strictly unequal active costs on every device pair.
        assert np.all(ed!=eg)
        emin = (a if ed[0]<eg[0] else 0,b if ed[1]<eg[1] else 0)
        original = sorted({(max(0,min(a,r+dx)),max(0,min(b,s+dy)))
                           for r,s in (center,emin) for dx,dy in ((0,0),(1,0),(-1,0),(0,1),(0,-1))})
        if ordinary:
            return tuple(original)
        cost = np.r_[a*eg[0]+b*eg[1],ed-eg]
        chosen = synthesize(time,np.empty((0,3)),[center],cross,cost,a,b,len(original))
        chosen.extend(v for v in original if v not in chosen)
        return tuple(chosen[:len(original)])

    @lru_cache(maxsize=32768)
    def extension(self,w,g,d,q0,q1,cluster):
        j = self.j[self.edges[w]:self.edges[w+1]]
        mode = np.full(len(j),g,np.uint8)
        for k,q in enumerate((q0,q1)):
            ix = np.flatnonzero(j[:,1]==k)
            if cluster:
                mode[ix[:q]] = d
            elif len(ix):
                mode[ix[np.diff(np.arange(len(ix)+1)*q//len(ix))>0]] = d
        return mode.tobytes()

    @lru_cache(maxsize=8192)
    def transition(self,b,ticks):
        p = self.plant
        slope = p.beta*np.asarray(b)
        lam,V = np.linalg.eigh((-p.K+np.diag(slope))/np.outer(p.sq,p.sq))
        dt = ticks/WINDOW
        F = ((V*np.exp(lam*dt))@V.T)*p.sq[None,:]/p.sq[:,None]
        B = ((V*(np.expm1(lam*dt)/lam))@V.T)/np.outer(p.sq,p.sq)
        return F,B

    def advance(self,theta,mean,ticks):
        F,B = self.transition(tuple(np.round(mean[8:],12)),ticks)
        return F@theta+B@mean[:8]

    def build(self,width,opt,until):
        parents = [dict(config=b"",f=(0,0),k=self.entry,theta=self.ini,
                        peak=float(max(self.ini[px.obs])+35),energy=0.)]
        stages = []
        for w,(start,stop) in enumerate(zip(self.edges[:-1],self.edges[1:])):
            final = w+2==len(self.edges)
            left,end = w*WINDOW,self.H if final else (w+1)*WINDOW
            j = self.j[:stop]
            a,b = map(int,np.bincount(j[start:,1],minlength=2))
            pool = {}
            tried = 0
            for p in parents:
                for g in range(8):
                    if perf_counter()>=until:
                        raise TimeoutError
                    for d in range(8,12):
                        delays = [int(max(0,p["f"][u]+5*(p["k"][u]!=f)-left)) for u,f in enumerate((g,d))]
                        for q in self.quotas(a,b,g,d,*delays,opt.get("ordinary",False))[:opt["quota"]]:
                            cfg = p["config"]+self.extension(w,g,d,*q,opt.get("cluster",False))
                            if cfg in pool:
                                continue
                            tried += 1
                            plan,ok = x.cm.replay(j,np.frombuffer(cfg,np.uint8),self.H,self.entry)
                            if not ok:
                                continue
                            means,free,cl = moments(j,plan,left,end,self.entry,px.idle,px.ib,px.act,px.bs)
                            th,peak = p["theta"],p["peak"]
                            for m,mean in enumerate(means):
                                th = self.advance(th,mean,min(BIN,end-left-m*BIN))
                                peak = max(peak,35+max(th[px.obs]))
                            occ = max(delays[0]+(a-q[0])*px.dur[0,g]+(b-q[1])*px.dur[1,g],
                                      delays[1]+q[0]*px.dur[0,d]+q[1]*px.dur[1,d])
                            risk = peak
                            if not final:
                                risk = occ/WINDOW if opt.get("load_risk") else max(peak,35+max(self.advance(th,means[:4].mean(axis=0),WINDOW)[px.obs]))
                            # E35 uses the full prefix ledger and includes any cross-boundary spill.
                            drain = int(max(plan[:,2])+2)
                            horizon = max(end,drain)
                            energy = float(x.ref_fast(j,plan,horizon,self.entry))
                            pool[cfg] = dict(config=cfg,id=cfg,f=free,k=cl,theta=th,peak=peak,
                                             risk=risk,drain=drain,energy=energy)
            stages.append([tried,len(pool)])
            if not pool:
                return [],stages
            ordered = sorted(pool.values(),key=lambda s:(round(s["energy"],11),s["config"]))
            if final:
                return sorted(ordered,key=lambda s:(s["peak"]>80,max(0,s["peak"]-80),round(s["energy"],11),s["config"])),stages
            first = [] if opt.get("energy_beam") else diverse(ordered,False)
            picked = {s["config"] for s in first}
            parents = (first+[s for s in ordered if s["config"] not in picked])[:width]
        raise AssertionError("empty workload")

    def certificate(self,plan):
        key = x.schedule_hash(plan)
        if key not in self.cert_cache:
            x.cm.validate(self.j,plan,self.H,self.entry)
            L = x.cm.ledger(self.j,plan,self.H,self.entry)
            cert,tr = x.cm.evaluate(self.case["plant"],L,self.ini)
            data = dict(**cert,reference_J=L[2],switches=L[3],mapping=hashlib.sha256((plan[:,0]>=8).tobytes()).hexdigest(),
                        slack=float(min(self.j[:,2]-plan[:,2]-2)/10))
            self.cert_cache[key] = data,plan
        return key

    def refine(self,key,backend):
        cache_key = key,backend
        if cache_key not in self.dp_cache:
            _,plan = self.cert_cache[key]
            if backend=="P1":
                from p1_dvfs import optimize
                z,reserve = optimize(self,plan)
            else:
                L = x.cm.ledger(self.j,plan,self.H,self.entry)
                _,tr = x.cm.evaluate(self.case["plant"],L,self.ini)
                z = x.retime(self.j,plan,self.H,self.entry,L,self.plant.beta*tr)
                reserve = 0
            self.dp_cache[cache_key] = (None if z is None else self.certificate(z),reserve)
        return self.dp_cache[cache_key]

    def arm(self,name,backend="P1"):
        opt = dict(CFG["defaults"])
        opt.update(CFG["arms"][name])
        start = perf_counter()
        until = start+CFG["budget"]["wall_s"]
        width,stages,seeds,visited = opt["width"],[],[],set()
        seed_limit = 20
        front_key = tuple((k,opt.get(k,False)) for k in ("width","quota","ordinary","load_risk","cluster","energy_beam"))
        if front_key in self.frontiers:
            seeds,stages = self.frontiers[front_key]
        timeout = False
        while front_key not in self.frontiers and len(seeds)<seed_limit:
            try:
                terminals,counts = self.build(width,opt,until)
            except TimeoutError:
                timeout = True
                break
            stages.append(dict(width=width,windows=counts))
            new = 0
            for s in terminals:
                cfg = s["config"]
                if cfg in visited: continue
                visited.add(cfg)
                p,ok = x.cm.replay(self.j,np.frombuffer(cfg,np.uint8),self.H,self.entry)
                assert ok
                key = self.certificate(p)
                if key not in seeds:
                    seeds.append(key)
                    new += 1
                if len(seeds)>=seed_limit or new>=2*width: break
            if not terminals or (new==0 and max(n for _,n in counts[:-1])<=width): break
            width *= 2
        if not timeout:self.frontiers[front_key]=seeds,stages
        c = lambda k:self.cert_cache[k][0]
        safe = sorted((k for k in seeds if c(k)["safe"]),key=lambda k:(c(k)["J"],k))
        reps = {}
        for k in safe:
            reps.setdefault(c(k)["mapping"],k)
        selected = list(reps.values())[:opt["maps"]]
        hot = sorted((k for k in seeds if c(k)["peak"]>80 and c(k)["mapping"] not in reps),
                     key=lambda k:(c(k)["J"],k))
        eligible = bool(hot and safe and c(hot[0])["J"]<c(safe[0])["J"]-1e-7)
        if eligible and not opt.get("safe_only"):
            selected = selected[:opt["maps"]-1]+[hot[0]]
        dp,attempts = [],[]
        for k in selected:
            if len(set(seeds+[v for _,v in dp]))>=24:break
            if perf_counter()>=until:
                timeout = True
                break
            out,reserve = self.refine(k,backend)
            attempts.append(dict(seed=k,reserve=reserve,result=out))
            if perf_counter()>until:
                timeout = True
                break
            if out is not None:dp.append((k,out))
        ids = list(dict.fromkeys(seeds+[v for _,v in dp]))
        assert len(ids)<=24
        best = min((k for k in ids if c(k)["safe"]),key=lambda k:(c(k)["J"],k),default=None)
        return dict(case=self.case["id"],arm=name,jobs_hash=x.schedule_hash(self.j),winner=best,
                    seed_best=safe[0] if safe else None,seeds=seeds,dp=dp,hot_only=len(hot),
                    hot_eligible=eligible,certificates={k:c(k) for k in ids},stages=stages,
                    backend=backend,attempts=attempts,timeout=timeout,wall_s=perf_counter()-start)

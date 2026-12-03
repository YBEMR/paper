"""Physical gates and archive-only steady comparisons for the simplification ladder."""

from itertools import product
import inspect
import json
from hashlib import sha256

import numpy as np

from model import (Action, CARRY, EPS, MIG, OUT, REG, VariableReplay,
                   Thermal, certificate_period, configure, csv_rows, fixed, ledger,
                   physical_key, raw_stream, recurrence, run_one, save, setup, snapshot,
                   timed_stream, verify_schedule)
from runtime import frequency_at
from dp import differential


def canonical_period(s,first,length):
    # Extend the inherited recurrence's lookback to cover D300 as well.
    src=inspect.getsource(recurrence)
    assert src.count("-.16-EPS")==2
    ns=dict(recurrence.__globals__)
    src=src.replace("-.16-EPS","-float(np.max(t.deadline-t.release))-EPS")
    exec(compile(src,"recurrence-with-true-relative-deadline","exec"),ns)
    return ns["recurrence"](s,first,length)


def json_out(name,data):
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,
                           default=lambda x:x.item())+"\n",encoding="utf8",newline="\n")


def stable_history(v):
    el,net,bypass=setup(v["case"])
    th=Thermal(net,el,bypass)
    limit=np.array([97,97,97,np.inf,80,np.inf])
    for load in (60,40,20):
        stream=raw_stream(((load,12),),v["deadline"])
        grid=el.capacity(load)
        indices=np.flatnonzero(grid["cap"]&grid["budget"])
        heat=el.heat(grid,indices,bypass)
        mean=net.steady(heat)[0]
        # Average node temperature cannot exceed its full-period maximum.
        mask=np.max(mean-limit,axis=1)<=EPS
        admissible=indices[mask]
        if not len(admissible):
            continue
        costs=heat[mask].sum(axis=1)
        order=np.lexsort((grid["b"][admissible],grid["a"][admissible],grid["dla"][admissible],
                         grid["gpu"][admissible],costs))
        for pos in order:
            i=admissible[pos]
            a=Action(grid["gpu"][i],grid["dla"][i],int(grid["a"][i]),int(grid["b"][i]))
            s=fixed(stream,el,a)
            if np.any(s.end[:,3]>stream.deadline+EPS) or not canonical_period(s,4,2):
                continue
            r=certificate_period(s,th,4,2)
            if r and r["status"]==r["startup_status"]=="safe":
                q=run_one(s,el,net,bypass,4,2)
                assert q["independent_startup"]==q["independent_period"]=="safe"
                rate=th.rate
                tau=-1/rate[-1]
                n=int(np.ceil(5*tau/2))*2
                p=th.fixed_point(ledger(s,el,bypass,4,6))
                start=th.run(ledger(s,el,bypass,0,4))[0]
                y=p+np.exp((n-4)*rate)*(start-p)
                temp=th.to_temp(y)
                assert np.all(temp<=th.to_temp(p)+1e-9)
                assert frequency_at(s,4)==a.freq
                return dict(action=a,load=load,temperature=temp.tolist(),pending=snapshot(s,4),
                    freq=a.freq,history_s=n,tau_s=float(tau),period_hot_hi=r["hot_hi"],
                    period_ttp_hi=r["ttp_hi"],period_w=r["power_w"],**q)
    raise RuntimeError(f"No certified history for {v['label']}")


def input_record():
    rows=[]
    for name,phases in REG["flows"].items():
        raw={}
        for window,dl in ((2,(.1,.16)),(1,(.1,.16)),(1,(.3,.3))):
            s=timed_stream(phases,dl,window)
            ix=np.lexsort((s.kind,s.release))
            times=np.column_stack((s.release[ix],s.kind[ix]))
            w=s.deadline[ix]
            raw[window,dl]=(times,w)
            max_error=float(np.max(np.abs(w-times[:,0]-np.asarray(dl)[times[:,1].astype(int)])))
            assert max_error<1e-12
            rows.append(dict(flow=name,window_s=window,a_deadline_s=dl[0],b_deadline_s=dl[1],
                       released=len(times),same_abs_release_hash=sha256(times.tobytes()).hexdigest(),
                       true_deadline_hash=sha256(w.tobytes()).hexdigest(),window_index_hash=sha256(s.cohort[ix].tobytes()).hexdigest(),
                       terminal_accounting_s=s.horizon+max(dl),deadline_error_s=max_error))
        a,b,c=raw[2,(.1,.16)],raw[1,(.1,.16)],raw[1,(.3,.3)]
        assert np.array_equal(a[0],b[0]) and np.array_equal(b[0],c[0]) and np.array_equal(a[1],b[1])
        assert np.all(c[1]>b[1])
    return rows


def static_audit(variants):
    cache={}
    out=[]
    energy=[]
    ticks=[]
    for v in variants:
        c=v["case"]
        f=c["power_family"],c["mode"]
        if f not in cache:
            cache[f]=csv_rows(CARRY.parent/"power_evidence"/"results"/f"matched_{f[0]}_{f[1]}.csv.gz")
        for n in (20,40,60):
            datasets=[r for r in cache[f] if r["domain"]=="full" and r["b_per_s"]==str(n)
              and all(r[k]==c[k] for k in ("power","timing","fallback","thermal","ambient_c","bypass","rpa"))]
            assert len(datasets)==1,(v["label"],c,n)
            selection=datasets[0]
            out.append(dict(variant=v["label"],case=v["anchor"],mode=c["mode"],rpa=c["rpa"],
                c_scale=c["c_scale"],b_per_s=n,**{k:selection.get(k) for k in (
                "category","admissible","safe_quotas","energy_j","energy_hot_c","energy_ttp_c",
                "energy_gpu","energy_dla","energy_a_dla","energy_b_dla","safe_j","safe_hot_c",
                "safe_ttp_c","safe_gpu","safe_dla","safe_a_dla","safe_b_dla")}))
        el,_,_=setup(c)
        p=VariableReplay(v,((60,2),),None)
        for g,d in product(el.op["gpu"],el.op["dla"]):
            idx=p.lookup[g,d]
            for k,m in product(range(2),range(2)):
                dt=p.dt[idx[0],idx[1],k,m]
                w=p.w[idx[0],idx[1],k,m]
                mask=p.lane[k,m]>=0
                up=np.ceil(dt[mask]/.0001-1e-10)*.0001
                down=np.floor(dt[mask]/.0001+1e-10)*.0001
                energy.append(dict(variant=v["label"],mode=c["mode"],gpu=g,dla=d,kind="AB"[k],
                    main=("gpu","dla")[m],gpu_ms=sum(dt[p.lane[k,m]==1])*1000,
                    dla_ms=sum(dt[p.lane[k,m]==2])*1000,cpu_ms=(dt[0]+dt[3])*1000,
                    busy_increment_mj=1000*float(dt@w),isolated_board_mj=1000*float(
                    dt@w + dt[1]*(el.power["background"]+el.idle(("gpu","dla")[m],(g,d)[m])))))
                ticks.append(dict(variant=v["label"],gpu=g,dla=d,kind="AB"[k],main=("gpu","dla")[m],
                    real_chain_ms=sum(dt)*1000,safe_ceil_over_chain_ms=sum(up-dt[mask])*1000,
                    unsafe_floor_removed_chain_ms=sum(dt[mask]-down)*1000,
                    real_main_ms=dt[1]*1000,safe_ceil_main_pct=100*(up[1]-dt[1])/dt[1]))
    return out,energy,ticks


def run():
    variants=configure()
    from model import bind
    bind()
    from model import scheduler_methods
    from dp import refine
    stored={}
    by_variant={}
    histories=[]
    dp_checks=[]
    for v in variants:
        key=(physical_key(v),tuple(v["deadline"]))
        if key not in stored:
            stored[key]=stable_history(v)
        env=stored[key]
        by_variant[v["label"]]=env|{"action":env["action"].__dict__}
        prefix=VariableReplay(v,((env["load"],2),),env)
        # Bind the certified kernel adapter. This tests both clocks and the
        # queue identity at the seam under the actual chosen window length.
        scheduler_methods(v,refine)
        s=prefix.make([env["action"]]*(2//v["window"]))
        assert snapshot(s,prefix.offset)==env["pending"],v["label"]
        assert frequency_at(s,prefix.offset)==env["freq"]
        verify_schedule(s)
        histories.append(dict(variant=v["label"],window_s=v["window"],deadline=v["deadline"],
            action=env["action"].text,pending_count=len(env["pending"]),**{k:env[k] for k in
                ("load","history_s","tau_s","period_hot_hi","period_ttp_hi","period_w","independent_startup")}))
        if v["stage"]=="nominal":
            problem=VariableReplay(v,((60,4),),None)
            dp_checks.extend(dict(variant=v["label"],**q) for q in differential(problem))
        print(v["label"],env["load"],round(env["period_hot_hi"],3),len(env["pending"]),flush=True)
    archived=json.loads((MIG/"results"/"thermal_inputs.json").read_text(encoding="utf8"))
    for case,record in archived.items():
        regenerated=by_variant["base_"+case]
        assert regenerated["action"]==record["action"]
        assert np.allclose(regenerated["temperature"],record["temperature"],atol=1e-10,rtol=0)
        assert regenerated["pending"]==sorted(tuple(row[:1]+row[2:]) for row in record["pending"])
    static,energies,ticks=static_audit(variants)
    save(OUT,"steady_archive",static)
    save(OUT,"task_capacity_energy",energies,True)
    save(OUT,"integer_timing",ticks,True)
    save(OUT,"release_invariants",input_record())
    save(OUT,"histories",histories)
    save(OUT,"dp_exhaustive",dp_checks)
    json_out("history_state.json",by_variant)
    json_out("preflight_pass.json",dict(passed=True,variant_count=len(variants),
             histories_independently_certified=len(stored),archived_histories_matching=len(archived),
             dp_differential_rows=len(dp_checks),
             checks=["Same release bytes across window and deadline steps", "True deadlines and full certified queues",
                     "Conservative integer-timing shadow", "Unchanged physical archive lookup", "DP enumerator agreement"]))


if __name__=="__main__":
    run()

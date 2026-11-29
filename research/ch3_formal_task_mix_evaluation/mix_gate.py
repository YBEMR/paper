"""Audit both constructors without searching any formal instance; replay only neutral plans."""
from contextlib import contextmanager
import hashlib
import inspect
import json
from pathlib import Path
import sys
import time
from mix_adapter import bound, expected_counts


@contextmanager
def native_registry(tr,registry):
    api = tr.m.RUN[0]
    old = (tr.m.u2.REG,api.REG)
    tr.m.u2.REG = api.REG = registry
    try:
        yield
    finally:
        tr.m.u2.REG,api.REG = old


def constructor_check(tr,obj,reg,dest):
    import numpy as np
    from simplified import window_types, load_planes
    from frequency import data_for
    from frozen_bench import operators
    bench = sys.modules["frozen_bench"]
    with bound(tr,obj,reg) as rows:
        eng,flow = tr.m.build(obj,dest)
        assert flow.p.req==eng.p.req==rows and flow.p.kinds==eng.p.kinds
        assert flow.p.n==eng.p.n==3*len(rows)
        assert eng.p.horizon==flow.p.horizon==obj["horizon_ticks"]
        assert eng.p.boundaries==flow.p.boundaries==list(range(10000,obj["windows"]*10000,10000))
        assert np.array_equal(eng.p.initial,flow.p.initial) and eng.p.ta==flow.p.ta==35
        assert all(eng.p.dur(3*i,0,0)==flow.p.dur(3*i,0,0) and
                   eng.a[i]==flow.eng.a[i] and eng.q[i]==flow.eng.q[i] and eng.D[i]==r["deadline_tick"]
                   for i,r in enumerate(rows))
        for i,row in enumerate(rows):
            assert row["request"] == i and eng.types[i] == row["kind"]
            assert eng.ps[i] == max(row["release_tick"], eng.a[i-1] if i else 0)
            for stage, name in enumerate(("pre","main","post")):
                pos = 3*i + stage
                key = row["kind"]+"."+name
                assert eng.p.kinds[pos] == flow.p.kinds[pos] == key
                for device,opp in eng.p.options[pos]:
                    assert eng.p.dur(pos,device,opp) == eng.p.profile[key,device,opp][0]
                    assert eng.p.exact[key,device,opp] == flow.p.exact[key,device,opp]
        assignments = bytearray()
        meta = []
        for j,(na,nb) in enumerate(expected_counts(obj["word"],obj["mix_pct"])):
            types,a,b = window_types(flow,j)
            assert (a,b)==(na,nb)
            x,y = eng.quota({"f":(0,0),"k":(0,0)},j,(0,0),(a,b))
            ext = flow.extension(types,a,b,0,0,x,y)
            assert len(ext)==a+b and (0<=x<=a and 0<=y<=b)
            assigned = np.frombuffer(ext,np.uint8)>=10
            assert (int(sum(assigned[types==0])),int(sum(assigned[types==1])))==(x,y)
            assignments.extend(ext)
            endpoints=[]
            for g,n in api_pairs(tr):
                plane=load_planes(flow,j,{"f":(0,0),"k":(g,n)},g,n,a,b)
                gpu=(a*eng.length["A",2,g]+b*eng.length["B",2,g])/10000
                npu_load=(a*eng.length["A",3,n]+b*eng.length["B",3,n])/10000
                assert np.allclose(plane[:,0],(gpu,0),rtol=0,atol=1e-12)
                assert np.allclose(plane[:,0]+plane[:,1:]@(a,b),(0,npu_load),rtol=0,atol=1e-12)
                if (g,n) in ((0,0),(9,2)):endpoints.append([g,n,gpu,npu_load])
            meta.append(dict(A=a,B=b,quota_NPU_A=x,quota_NPU_B=y,plane_pairs_checked=30,
                             endpoint_examples_g_n_gpu_npu=endpoints))
        assert len(assignments)==eng.n
        npu = np.asarray(assignments)>=10
        per_device = []
        for dev,ids in ((2,np.flatnonzero(~npu)),(3,np.flatnonzero(npu))):
            ready,latest,epoch,dur,*_ = data_for(eng,ids,dev,0,None)
            assert dur.shape==(len(ids),10 if dev==2 else 3)
            assert np.array_equal(ready,[eng.a[i] for i in ids])
            assert np.array_equal(latest,[rows[i]["deadline_tick"]-eng.q[i] for i in ids])
            assert np.array_equal(epoch,[(rows[i]["release_tick"]//10000)*10000 for i in ids])
            per_device.append(len(ids))
        bench.ACTIVE = flow
        ops = operators()
        model = ops["Compact"](flow.p)
        assert model.n==len(rows) and len(model.ops)==13 and "1/len(cfg)" in inspect.getsource(ops["mutate"])
        del bench.ACTIVE
        sha = hashlib.sha256(tr.m.u2.table(rows)).hexdigest()
        return dict(case=obj["case"],mix_pct=obj["mix_pct"],input_sha256=sha,search_sha256=sha,
                    handoff_sha256=hashlib.sha256(tr.m.u2.table(eng.p.req)).hexdigest(),
                    stages=flow.p.n,windows=meta,deadline_ticks=[min(eng.D),max(eng.D)],
                    reconstructed_assignment_count=len(assignments),dp_device_counts=per_device,
                    ga_chromosome_length=model.n,ga_mutation_formula="1/len(cfg)",horizon_ticks=eng.p.horizon)


def api_pairs(tr):
    pairs=tr.m.RUN[0].e.p1.PAIRS
    assert len(pairs)==30
    return pairs


def candidate_signature(tr,obj,dest):
    from simplified import expand
    api = tr.m.RUN[0]
    flow = tr.m.u2.make_flow(api,obj,dest)
    stage = dict(actions=[],groups=[])
    pool,ok = expand(flow,0,[api.e.initial(flow)],"NT",time.perf_counter(),float("inf"),stage)
    assert ok and pool
    # Exclude the group end_s diagnostic. Every candidate action, score and retained state is compared.
    raw = tr.m.u2.raw
    return dict(count=len(pool),actions=len(stage["actions"]),
                pool_sha256=hashlib.sha256(raw(list(pool.items()))).hexdigest(),
                actions_sha256=hashlib.sha256(raw(stage["actions"])).hexdigest())


def regression(tr,obj,reg,dest):
    with native_registry(tr,reg):
        old = candidate_signature(tr,obj,dest/"native")
    with bound(tr,obj,reg):
        new = candidate_signature(tr,obj,dest/"registered")
    assert old==new
    return dict(native=old,registered=new)


def physical(tr,obj,reg,src,dest):
    import numpy as np
    def replay():
        eng,(config,r,certificate,trace) = tr.m.u2.intake(obj,src,dest,tr.m.RUN)
        m = certificate["metrics"]
        assert len(config)==obj["requests"] and len(r["starts"])==len(config)
        assert trace[0,0]==0 and trace[-1,1]==obj["horizon_ticks"]
        assert np.array_equal(trace[:-1,1],trace[1:,0]) and np.array_equal(trace[:-1,18:22],trace[1:,14:18])
        assert np.array_equal(trace[0,14:18],eng.p.initial)
        parts = {k:m[k] for k in ("base_J","activity_J","switch_J","temperature_J","external_J")}
        assert abs(sum(parts.values())-m["E_J"])<1e-8
        assert m["min_deadline_slack_ms"]>=0 and m["status"]=="SAFE"
        return dict(plan=certificate["plan_sha256"],trace_sha256=hashlib.sha256(trace.tobytes()).hexdigest(),
                    metrics_sha256=hashlib.sha256(tr.m.u2.raw(m)).hexdigest(),energy=m["E_J"],
                    parts=parts,initial_C=eng.p.initial.tolist(),events=len(trace),horizon_ticks=obj["horizon_ticks"],
                    switches=m["switch_count"],peak_hi=m["peak_hi"],deadline_slack_ms=m["min_deadline_slack_ms"],
                    rows=3*len(config))
    with bound(tr,obj,reg):
        verified = replay()
    if obj["mix_pct"]==0:
        with native_registry(tr,reg):
            assert verified==replay()
        verified["unchanged_native_regression"] = True
    return verified

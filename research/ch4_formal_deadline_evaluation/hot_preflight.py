"""Run the actual HOT direct handoff at each registered neutral request composition."""
import inspect
import os
from pathlib import Path
import tempfile
import time

import importlib.util

spec=importlib.util.spec_from_file_location("load_runner",Path(__file__).with_name("run.py"))
run=importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
from registered import LEVELS, REG, REGISTRATION
from deadline_adapter import bound


def probe(tr, pct, raw, folder):
    import heat
    import numpy as np

    obj=REGISTRATION["NEUTRAL",pct]
    f, m, online = tr.f, tr.m, tr.paired.online
    binding=[]
    audit=run.records(raw/"search.jsonl")
    first=next(e["point"] for e in audit if e["event"]=="certificate" and e["point"]["status"]=="SAFE")
    safe_source=raw/"search/physical/evidence"/obj["case"]/first["plan"]
    with bound(tr,obj,REG) as (requests,changes):
        native=m.build
        def checked(unit,target):
            eng,flow=native(unit,target)
            assert unit==obj and eng.p.req==flow.p.req==requests and eng.p.ta==flow.p.ta==35
            digest=run.sha256(m.u2.table(eng.p.req)).hexdigest()
            assert digest==obj["input_sha256"]
            binding.append(dict(path=target.relative_to(folder).as_posix(),deadline_ms=pct,requests=len(requests),
                                input_sha256=digest,horizon=eng.p.horizon))
            return eng,flow
        m.build=checked
        try:
            eng,flow=m.build(obj,folder/"handoff")
            eng.out=folder/"search/physical"
            cfg=m.genes(run.read_json(safe_source/"plan.json"))
            engine_heat=eng.cert.__globals__
            symbol=next(k for k,v in engine_heat.items() if v is heat.evaluate)
            original=engine_heat[symbol]
            source=inspect.getsource(original)
            text='max(hi)<=80 else "HOT" if max(lo)>80'
            assert source.count(text)==1
            threshold=float(max(eng.p.initial))-.1
            namespace=dict(original.__globals__)
            exec(compile(source.replace(text,f'max(hi)<={threshold!r} else "HOT" if max(lo)>{threshold!r}'),
                         "<neutral HOT classifier fixture>","exec"),namespace)
            engine_heat[symbol]=namespace[original.__name__]
            try:
                hot,seed_trace=eng.cert(cfg,eng.replay(cfg))
            finally:
                engine_heat[symbol]=original
            point=m.endpoint(hot)
            assert point["status"]=="HOT" and point["peak"]==first["peak"] and point["plan"]==first["plan"]
            ref=online.select,online.refine_hot,f.arm_alarm
            seed={"t":0.,"point":point}
            start=time.perf_counter()
            f.ORIGIN=m.CLOCK=start
            online.select=lambda *args: ([seed],{"fixture":True})
            online.refine_hot=tr.cold.direct
            f.arm_alarm=lambda _deadline:None
            try:
                online.refine(obj,folder,[seed])
            finally:
                online.select,online.refine_hot,f.arm_alarm=ref
            events=run.records(folder/"refine.jsonl")
            assert any(e["event"]=="map_start" and e["kind"]=="HOT" for e in events)
            assert any(e["event"]=="map_end" and e["rank"]==4 for e in events)
            certs=[e["point"] for e in events if e["event"]=="certificate" and e["stage"]=="map4/direct"]
            assert certs and binding[-1]["path"]=="map4/handoff"
            for cert in certs:
                p=folder/"map4/direct/evidence"/obj["case"]/cert["plan"]
                assert len(run.read_json(p/"plan.json")["rows"])==3*len(requests)
                with np.load(p/"trace.npz",allow_pickle=False) as data:
                    trace=data["events"]
                    assert np.array_equal(trace[0,14:18],seed_trace[0,14:18])
                    assert trace[-1,1]==obj["horizon_ticks"]
                assert cert["status"]=="SAFE" and cert["peak"]<=80
        finally:
            m.build=native
    return dict(registered=point,replayed=certs,bindings=binding,test_threshold_C=threshold,
                live_thermal_limit_C=80,wall_s=time.perf_counter()-start)


def main():
    root=Path(run.read_json(run.HERE/"config/admission.json")["root"])
    with tempfile.TemporaryDirectory() as tmp:
        scratch=Path(tmp)
        os.environ.update(U1_OUT=str(scratch/"scratch"),M1G_RAW=str(scratch/"template"),NUMBA_CACHE_DIR=str(scratch/"jit"))
        run.common.load_runtime(scratch)
        import transfer as tr
        tr.init()
        evidence={str(p):probe(tr,p,root/f"live/D{p}/NEUTRAL/r1-Ch4",scratch/f"D{p}") for p in LEVELS}
    run.dump(run.HERE/"config/hot_preflight.json",dict(passed=True,loads=evidence,
        fixture_only="Lower an offline classifier threshold to create a neutral HOT seed and force its nomination. The actual tail handoff, direct optimizer and certificate use the registered deadline and frozen 80 C model."))
    print("HOT direct handoff passed at all three deadline levels")


if __name__=="__main__":
    main()

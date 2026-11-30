"""Exercise the frozen deadline path and the fourth-chapter quota inputs."""
import ast
from hashlib import sha256
import inspect
import json
import textwrap

import deadline_gate as gate
from deadline_adapter import bound
from registered import FORMAL, HERE, HISTORICAL, LEVELS, REG, REGISTRATION


def source_audit(tr):
    import route
    import simplified
    import frequency
    api,fourth,_,_=tr.m.RUN
    paths=[tr.make,simplified.expand,api.Flow.candidates,api.Flow.ledger,
           fourth.Engine.quota,route.Coordination.early_job,route.Coordination.after_record,
           tr.f.handoff,tr.paired.online.handoff,tr.cold.direct,frequency.data_for]
    result=[]
    for fn in paths:
        source=textwrap.dedent(inspect.getsource(fn))
        tree=ast.parse(source)
        hits=[n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and
              type(n.value) in (int,float) and n.value in (1.3,300,2999,3000,3010,13000)]
        assert not hits,(fn.__qualname__,hits)
        result.append(dict(function=fn.__qualname__,module=fn.__module__,
                           sha256=sha256(source.encode()).hexdigest(),fixed_deadline_literals=hits))
    return result


def validate(tr,root):
    import heat
    import model
    gate.REG=REG
    gate.HERE=HERE
    gate.OLD=HERE.parent/"ch4_formal_ambient_evaluation/config/ambient_physics_fixture/original35"
    cases={(o["id"],o["deadline_ms"]):o for o in FORMAL}
    cases.update({("NEUTRAL",d):REGISTRATION["NEUTRAL",d] for d in LEVELS})
    checked=gate.input_and_physics(tr,cases,HISTORICAL,root/"physics")
    fixed=checked["fixed_schedule"]
    baseline=fixed[300]
    rejections={}
    for d in LEVELS:
        result=fixed[d]
        assert result["status"]=="SAFE" and result["illegal_rejected"]
        assert result["last_completed_tick"]==baseline["last_completed_tick"]
        assert result["trace_sha256"]==baseline["trace_sha256"]
        assert abs(result["J"]-baseline["J"])<1e-10
        assert abs(result["min_slack_ms"]-baseline["min_slack_ms"]-(d-300))<1e-9
        obj=cases["NEUTRAL",d]
        with bound(tr,obj,REG):
            eng,_=tr.m.build(obj,root/f"late-D{d}")
            proof=HERE/"config/fixed_deadline_witnesses"/f"D{d}_tail401"
            plan=json.loads((proof/"plan.json").read_bytes())
            rows=list(map(tuple,plan["rows"]))
            i=len(rows)-1
            u,k,_=rows[i]
            limit=eng.p.req[-1]["deadline_tick"]
            rows[i]=(u,k,limit+1-eng.p.dur(i,u,k))
            finish=eng.p.finish(i,rows[i])
            assert finish==limit+1<=eng.p.horizon
            try:
                heat.evaluate(eng.p,(rows,{tuple(v) for v in plan["low"]}),cert=True,trace=True)
            except model.Invalid as exc:
                assert str(exc) in ("timing","deadline")
                rejections[d]=dict(late_by_ticks=finish-limit,finish_tick=finish,
                                   actual_deadline_tick=limit,horizon_ticks=eng.p.horizon,
                                   message=str(exc))
            else:
                raise AssertionError("Continuous certification accepted completion after the true deadline")
    checked["continuous_late_rejections"]=rejections
    checked["fourth_chapter_source_audit"]=source_audit(tr)
    (HERE/"config/input_audit.json").write_bytes((json.dumps(checked,indent=2,ensure_ascii=False)+"\n").encode())

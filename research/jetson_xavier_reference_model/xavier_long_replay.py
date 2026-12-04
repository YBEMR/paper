"""Replay one legal heavy recipe at fixed clocks for up to 600 seconds."""
import numpy as np

from thermal import read_json, write_csv, write_json
from xavier_campaign import HEAVY, LIGHT, binding, history, menus
from xavier_runtime import (Physics, TEMP, TICK, classify, jobs, ledger, map_jobs, schedule,
                            verify)


def replay():
    scope,_ = binding()
    choices = {count:menus(count,scope["synthesize"]) for count in (LIGHT,HEAVY)}
    j = jobs((HEAVY,))
    high = max(a.key[0] for a in choices[HEAVY])
    action = min((a for a in choices[HEAVY] if a.key[0] == high),
                 key=lambda a:(a.drain,a.score_j,a.key))
    who, clock = map_jobs(j, (HEAVY,), (action.key,))
    times = schedule(j,who,clock,high)
    slack, legal = verify(j,times,who,clock,high)
    assert legal and times[3] == high
    events = ledger(j,times,who,clock,high)
    detail = {"recipe":action.key,"cycle_seconds":j.horizon*TICK,"requests_per_cycle":len(clock),
              "min_deadline_slack_ms":slack*TICK*1000,"conditions":{}}
    rows = []
    second = sorted({*range(5,601,5),1,16,60,120,300,600})
    for name,payload in read_json("five_family_models.json")["main"].items():
        phys = Physics(payload)
        warm, cold, initial,_ = history(phys,choices)
        assert initial == high
        # Recover an exact affine one-cycle map via eight independent
        # perturbations of the modal propagator, and check an arbitrary state.
        b = phys.walk(events,np.zeros(8))[0]
        M = np.column_stack([phys.walk(events,x)[0]-b for x in np.eye(8)])
        assert M.min() >= -1e-10
        np.testing.assert_allclose(M@warm+b,phys.walk(events,warm)[0],atol=1e-8,rtol=0)
        op = np.eye(9)
        op[:8,:8], op[:8,8] = M,b

        def state(start,cycles):
            return (np.linalg.matrix_power(op,cycles)@np.r_[start,1.])[:8]

        for tag, x in (("carry",warm),("reset",cold)):
            monotone = bool(np.all(M@x+b >= x-1e-10))
            due = set(second)
            lookup = {}
            for sec in (second if monotone else range(1,601)):
                result = phys.walk(events,state(x,sec-1))
                lookup[sec] = (result[1],result[2],classify(result[1],result[2]))
            if monotone:
                low,hi = 0,601
                while hi-low>1:
                    h = (low+hi)//2
                    result = phys.walk(events,state(x,h-1))
                    if classify(result[1],result[2])=="hot":
                        hi = h
                    else:
                        low = h
                first = hi if hi<=600 else None
            else:
                first = next((k for k,(_,_,status) in lookup.items() if status=="hot"),None)
            for sec in sorted(due):
                lo,hi,status = lookup[sec]
                rows.append([name,tag,sec,max(lo[:5]),max(hi[:5]),hi[6],status])
            detail["conditions"][name+"/"+tag] = {
                "initial_C":(TEMP+x).tolist(), "monotone_cycle_state":monotone,
                "first_cycle_certified_hot":first,
                "cycle_600_status":lookup[600][2],
                "cycle_600_peak_hi_C":float(max(lookup[600][1][:5])),
                "cycle_600_TTP_hi_C":float(lookup[600][1][6]),
            }
    write_csv("xavier_long_replay.csv", ("model","entry","second","hot_lo_C","hot_hi_C","TTP_hi_C",
                                        "cycle_status"), rows)
    write_json("xavier_long_conditions.json", detail)


if __name__ == "__main__":
    replay()

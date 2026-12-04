"""Long certified replays of the capacity-normalized SSD comparison."""
import csv
from itertools import product
import json

import numpy as np

from models import Electric, OUT, REG, nx
from study import CROSS, certify_schedule, csv_save, ledger, network_map, replay

def main():
    with (OUT/"continuous_timing.csv").open(encoding="utf8",newline="") as handle:
        source=list(csv.DictReader(handle))
    rows=[]
    timing=[]
    for item in source:
        chosen=set(item["roles"].split("|"))
        if (item["pair"]!=" / ".join(CROSS) or item["basis"]!="normalized"
                or item["flow"] not in ("load","mix") or item["duration_s"]!="16"
                or not chosen&{"low","extended_cool","enhanced_cool"} or item["timing"]!="pass"):
            continue
        el=Electric(item["mode"],CROSS)
        actions=tuple(tuple(x) for x in json.loads(item["actions"]))
        rates=tuple(tuple(x) for x in json.loads(item["counts"]))
        nets=network_map()
        if el.agx:
            networks=[nets["agx"]]
        else:
            networks=[nets["extended"],nets["enhanced"],nets["enhanced_2"],
                      nx("local_dominant",transfer=1.55)]
        for horizon in (60,120):
            phases=[(r,horizon//len(rates)) for r in rates]
            schedule=certify_schedule(el,phases,actions)
            ctx=dict(item)|dict(duration_s=horizon,slack_ms=1000*schedule[3],requests=schedule[-1],
                                switches=len(schedule[1]),timing="pass" if schedule[3]>=-1e-9 else "deadline")
            timing.append(ctx)
            if ctx["timing"]!="pass":
                continue
            power=ledger(el,schedule)
            seam=schedule[2][1]
            for net,ambient,warm,reset in product(networks,REG["ambient_C"],(False,True),(False,True)):
                initial=tuple(x[0] for x in el.clocks)
                beta=el.slopes("freq")[initial[0]]
                entry=net.steady(el.base(initial),ambient,beta) if warm else np.full(len(net.c),ambient)
                summary,_=replay(net,el,power,entry,ambient,"freq",seam,reset)
                record=ctx|dict(thermal=net.name,ambient_C=ambient,entry="warm" if warm else "cold",
                                feedback="freq",reset=reset,independent=False)|summary
                rows.append(record)
    assert rows and {row["mode"] for row in rows}=={"MAXN","agx"}
    csv_save("normalized_long.csv.gz",rows)
    csv_save("normalized_long_timing.csv",timing)
    print("Normalized long certificates:",len(rows),"timing receipts:",len(timing),flush=True)
if __name__=="__main__":
    main()

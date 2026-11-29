"""Charge mutually exclusive parts of each observed wall-clock budget."""
from collections import Counter

from formal_data import ARMS, OUT, read, records, table

PRIORITY = ("cert_and_write", "completed_dp", "construct_and_score", "instance", "map_handoff",
            "selection", "ga_handoff", "genetic", "literature_adjustment", "unattributed")


def intervals(stream, end, mapping):
    spans, active, interrupted = [], {}, []
    for row in stream:
        t, event, task = row["t"], row.get("event"), row.get("task")
        if t > end:
            continue
        if event == "begin" and task in mapping:
            active[task] = t
        close = "search_cert" if event == "certificate" and "search_cert" in active else (task if event=="end" else None)
        if close in active:
            spans.append((active.pop(close), t, mapping[close]))
    for name, t in active.items():
        spans.append((t,end,mapping[name]))
        interrupted.append(name)
    return spans, interrupted


def main():
    units, totals = [], []
    for r in read("cells"):
        d = OUT / "audit" / r["case"] / f"r{r['rep']}-{r['arm']}"
        end = float(r["charged_s"])
        cutoff = min(55, end) if r["arm"] == "Proposed" and r["first_s"] and float(r["first_s"]) < 55 else end
        search = records(d / "search.jsonl.gz")
        tail = records(d / "refine.jsonl.gz")
        spans, cut = intervals(search, cutoff, dict(instance="instance", construct="construct_and_score",
                              search_cert="cert_and_write", ga_setup="ga_handoff", ga_search="genetic",
                              optimization="literature_adjustment"))
        other, cut_other = intervals(tail, end, dict(dp_cert="cert_and_write", selection="selection", handoff="map_handoff"))
        spans.extend(other)
        for path in d.glob("map*/events.jsonl.gz"):
            for row in records(path):
                if row.get("kind") == "dp" and row["t"] <= end:
                    spans.append((max(0.,row["t"]-row["elapsed_s"]),row["t"],"completed_dp"))
        points = sorted({0., end, *(v for start,stop,_ in spans for v in (start,stop))})
        times = dict.fromkeys(PRIORITY,0.)
        for lo, hi in zip(points,points[1:]):
            mid = (lo+hi)/2
            names = {name for b,e,name in spans if b<=mid<e}
            role = next((n for n in PRIORITY if n in names), "unattributed")
            times[role] += hi-lo
        assert abs(end-sum(times.values()))<1e-6
        units.append(dict(case=r["case"],arm=r["arm"],rep=r["rep"],charged_s=end,
                          actual_wall_s=r["wall_s"],interrupted_intervals=",".join(cut+cut_other),**times))
    for arm in ARMS:
        fs = [r for r in units if r["arm"]==arm]
        totals.append(dict(arm=arm,started=len(fs),**{k:sum(float(r[k]) for r in fs)
                           for k in ("actual_wall_s","charged_s",*PRIORITY)}))
    table("stage_ledger",units)
    table("stage_totals",totals)
    counts = Counter((r["arm"],r["outcome"]) for r in read("failures"))
    table("failure_summary",[dict(arm=arm,outcome=why,count=n) for (arm,why),n in sorted(counts.items())],
          ("arm","outcome","count"))


if __name__ == "__main__":
    main()

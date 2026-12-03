"""Phase coordination for the 60-second third-chapter experiment."""
from math import isfinite

SPLIT = 55
CAP = 60
RECOVERY_CAP = 5
MAX_MAPPINGS = 3


def eligible(point):
    return (point["status"] == "HOT" and point["slack"] >= 0
            and all(isfinite(point[key]) for key in ("peak", "J", "slack")))


def mapping(plan):
    return bytes(row[0] for row in plan["rows"])


def shortlist(candidates, load_mapping, cutoff):
    hot = (event for event in candidates
           if event["t"] < SPLIT and event["t"] <= cutoff and eligible(event["point"]))
    ordered = sorted(hot, key=lambda e: (e["point"]["peak"], e["point"]["J"],
                                         e["t"], e["point"]["plan"]))
    chosen = []
    seen = set()
    for event in ordered:
        devices = load_mapping(event["point"]["plan"])
        if devices in seen:
            continue
        seen.add(devices)
        chosen.append((event, devices))
        if len(chosen) == MAX_MAPPINGS:
            break
    return chosen


def recovery_deadline(search_stop, origin):
    return min(origin+CAP, search_stop+RECOVERY_CAP)


def install(tr, obj, dest):
    """Wrap the actual official baseline; its SAFE branch still runs natively."""
    f, paired = tr.f, tr.paired
    original_search, original_baseline = f.search, paired.baseline
    original_worker = f.worker
    physical = dest/"search/physical/evidence"/obj["case"]

    def search(item, version, folder):
        # Fork-local logger. The official search writes the certificate and
        # trace before emitting this event, and sets its own SAFE timer.
        log = f.log
        armed = False

        def observe(path, event, **fields):
            nonlocal armed
            log(path, event, **fields)
            if armed or path != dest/"search.jsonl" or event != "certificate":
                return
            point = fields["point"]
            if point["status"] == "SAFE":
                armed = True
            elif eligible(point) and f.T() < f.ORIGIN+SPLIT:
                source = physical/point["plan"]
                if all((source/name).is_file() for name in
                       ("plan.json", "certificate.json", "trace.npz")):
                    f.arm_alarm(f.ORIGIN+SPLIT)
                    armed = True

        f.log = observe
        original_search(item, version, folder)

    def baseline(item, folder, limit):
        assert item == obj and folder == dest and limit == CAP
        search_stop = None

        def worker(fn, args, until):
            nonlocal search_stop
            result = original_worker(fn, args, until)
            if fn is search:
                search_stop = f.ORIGIN+result["supervisor_t"]
            return result

        f.worker, f.search = worker, search
        try:
            original_baseline(item, folder, limit)
        finally:
            f.worker, f.search = original_worker, original_search
        assert search_stop is not None
        native = f.read(dest/"native.json")
        # Use the official SAFE gate verbatim, including its strict boundary.
        events = [e for e in f.readlog(dest/"search.jsonl")
                  if e["event"] == "certificate" and e["t"] < SPLIT]
        if any(e["point"]["status"] == "SAFE" for e in events):
            return
        if not any(eligible(e["point"]) for e in events):
            return
        end = recovery_deadline(search_stop, f.ORIGIN)
        if f.T() < end and native["refine"] is None:
            original_worker(recover, (tr, obj, dest, physical, search_stop, end), end)

    paired.baseline = baseline


def recover(tr, obj, dest, physical, search_stop, end):
    f = tr.f
    import hot
    assert hot.f is f
    f.arm_alarm(end)
    search = {(e["point"]["plan"], e["t"]): e for e in
              f.readlog(dest/"search.jsonl") if e["event"] == "certificate"}
    marks = [dict(search[(e["plan"], e["logged_t"])], t=e["t"])
             for e in f.readlog(dest/"delivery.jsonl") if e["stream"] == "search"]
    limit = search_stop-f.ORIGIN
    seeds = shortlist(marks, lambda plan: mapping(f.read(physical/plan/"plan.json")), limit)
    ledger = dest/"recovery.jsonl"
    f.log(ledger, "selection", search_stop_s=limit, until_s=end-f.ORIGIN,
          seeds=[dict(point=e["point"], t=e["t"], mapping=f.digest(devices))
                 for e, devices in seeds])
    if not seeds:
        return
    best = None
    for rank, (event, devices) in enumerate(seeds, 1):
        if f.T() >= end:
            break
        point = event["point"]
        tag = f"recovery/map{rank}"
        folder = dest/tag
        folder.mkdir(parents=True)
        f.log(ledger, "attempt", rank=rank, seed=point["plan"])
        eng, flow, seed = hot.handoff(obj, folder/"handoff", physical/point["plan"], point)
        f.log(ledger, "handoff", rank=rank)

        def emit(kind, **fields):
            nonlocal best
            if "stage" in fields:
                fields["stage"] = tag+"/"+fields["stage"]
            if kind == "certificate":
                proposal = fields["point"]
                src = dest/fields["stage"]/"evidence"/obj["case"]/proposal["plan"]
                assert mapping(f.read(src/"plan.json")) == devices
                # Preserve the complete certificate stream and its write receipt.
                f.log(dest/"refine.jsonl", kind, rank=rank, **fields)
                if proposal["status"] == "SAFE" and proposal["slack"] >= 0:
                    if best is None or (proposal["J"], proposal["plan"]) < (best["J"], best["plan"]):
                        best = proposal
            f.log(ledger, kind, rank=rank, **fields)

        tr.cold.direct(eng, flow, seed, folder, emit)
        f.log(ledger, "complete", rank=rank, best=best["plan"] if best else None)
    f.log(ledger, "finish", best=best["plan"] if best else None)

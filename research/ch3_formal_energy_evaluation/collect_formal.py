"""Archive new run evidence, recompute physical metrics and derive delivered incumbents."""
import argparse
import gzip
import json
import time
from collections import defaultdict, deque
from pathlib import Path

from formal_data import (ARMS, CASES, OUT, POINT, REG, TIMES,
                         digest, dump, read_json, records, table)
from physical_archive import PhysicalArchive


def archive_file(path, target):
    if path.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(gzip.compress(path.read_bytes(), compresslevel=5, mtime=0))


def outcome(search, receipt, events, best):
    if best:
        return "SAFE"
    if receipt["reason"] in ("fault", "cpu_guard"):
        return receipt["reason"]
    nat = next((r.get("result", {}) for r in reversed(search) if r["event"] == "natural"), {})
    if nat.get("final_status") == "NO_CONSTRUCTION":
        return "task timing construction failed" if nat.get("missing_stages") is not None else "quota pool empty"
    if search and search[-1].get("task") == "search_cert" and search[-1]["event"] == "begin":
        return "certificate deadline"
    if events:
        states = sorted({e["status"] for e in events if e["eligible"]})
        if states:
            return "delivered " + ",".join(states) + "; no SAFE"
    return "construction unfinished at deadline" if receipt["reason"] == "wall" else "no legal terminal delivered"


def deliveries(directory, case, arm, receipt, physical):
    streams = {key: records(directory / (key + ".jsonl")) for key in ("search", "refine")}
    confirmed = defaultdict(deque)
    for row in records(directory / "delivery.jsonl"):
        confirmed[(row["stream"], row["plan"], row["logged_t"])].append(row["t"])
    eligible_end = min(receipt["wall"], receipt["bound"])
    assert receipt["bound"] == 60
    certificates = []
    proof_cache = {}
    for stream, rows in streams.items():
        for event in rows:
            assert all(event[k] == case["input_sha256"] for k in ("input", "request_sha") if k in event)
            if event["event"] != "certificate":
                continue
            point = event["point"]
            pending = confirmed[(stream, point["plan"], event["t"])]
            delivered = pending.popleft() if pending else None
            if delivered is not None:
                assert delivered >= event["t"] >= 0
            stage = event.get("stage", "search/physical")
            source = "search/physical" if stream == "search" else stage
            if stream == "refine":
                assert arm == "Proposed" and stage.endswith("/direct")
            p = directory / source / "evidence" / case["case"] / point["plan"]
            # A closed cell addresses evidence by plan hash. Several logged deliveries
            # can point at the same on-disk evidence and the same physical endpoint.
            fingerprint = (p, json.dumps(point, sort_keys=True))
            if fingerprint not in proof_cache:
                proof_cache[fingerprint] = physical.add(p, point, case)
            proof = proof_cache[fingerprint]
            certificates.append(dict(stream=stream, stage=stage, logged_t=event["t"], t=delivered,
                                     status=point["status"], plan=point["plan"], J=point["J"],
                                     lo=point["bounds"][0], hi=point["bounds"][1],
                                     peak_C=point["peak"], slack_ms=point["slack"], **proof))
    assert all(not q for q in confirmed.values())
    certificates.sort(key=lambda e: (e["t"] is None, e["t"] if e["t"] is not None else e["logged_t"]))
    # Frozen search/refinement handoff convention; natural solver exit can be earlier.
    guard = 55 if arm == "Proposed" and any(
        e["stream"] == "search" and e["status"] == "SAFE" and e["t"] is not None
        and e["t"] < min(55, eligible_end) for e in certificates
    ) else eligible_end
    ladder = []
    for e in certificates:
        limit = min(eligible_end, guard) if e["stream"] == "search" else eligible_end
        e["eligible"] = int(e["t"] is not None and e["t"] <= limit)
        e["exclude"] = "" if e["eligible"] else ("unconfirmed delivery" if e["t"] is None else "past phase/cell cutoff")
        if e["eligible"] and e["status"] == "SAFE" and (not ladder or e["hi"] < ladder[-1]["lo"]):
            ladder.append(e)
    if arm == "GA":
        setup = next((e["t"] for e in streams["search"] if e.get("task") == "ga_setup" and e["event"] == "begin"), None)
        if setup is not None:
            assert ladder and ladder[0]["stage"] == "C2" and ladder[0]["t"] <= setup
        assert all(setup is not None and setup < e["logged_t"] for e in certificates if e["stage"] == "GA")
    return streams, certificates, ladder


def archive_flow(root, case):
    code = case["id"]
    assert digest((REG / "inputs" / case["input"]).read_bytes()) == case["input_sha256"]
    physical = PhysicalArchive(OUT / "physical" / code)
    cells, allcerts, steps, snapshots, failures = [], [], [], [], []
    prior_end = 0.
    core = None
    source = root / "formal" / code
    receipts = sorted(source.glob("*/receipt.json"), key=lambda p: read_json(p)["order"])
    for path in receipts:
        rc = read_json(path)
        d = path.parent
        arm, rep = rc["arm"], rc["rep"]
        assert arm in ARMS and rep in (1, 2, 3) and rc["case"] == code
        assert d.name == f"r{rep}-{arm}" and rc["start"] >= prior_end
        assert core is None or rc["core"] == core
        core, prior_end = rc["core"], rc["start"] + rc["wall"]
        meta = dict(case=code, arm=arm, rep=rep)
        streams, events, ladder = deliveries(d, case, arm, rc, physical)
        best = ladder[-1] if ladder else {}
        committed = [e for e in events if e["eligible"]]
        diagnostic = outcome(streams["search"], rc, events, best)
        allcerts.extend(dict(**meta, **p) for p in events)
        steps.extend(dict(**meta, **p) for p in ladder)
        for when in TIMES:
            current = next((p for p in reversed(ladder) if p["t"] <= when), {})
            snapshots.append(dict(**meta, seconds=when, **{k: current.get(k) for k in POINT}))
        for name in ("*.json*", "*.bin", "*.log", "search/run.json", "map*/events.jsonl",
                     "search/physical/partial/*/*.json", "search/physical/standalone/*/*.json"):
            for p in d.glob(name):
                archive_file(p, OUT / "audit" / code / d.name / (str(p.relative_to(d)) + ".gz"))
        nat = next((e.get("result", {}) for e in reversed(streams["search"]) if e["event"] == "natural"), {})
        if not best:
            failures.append(dict(**meta, outcome=diagnostic, stop=rc["reason"], missing_stages=nat.get("missing_stages"),
                                 last_event=streams["search"][-1]["event"] if streams["search"] else None,
                                 last_task=streams["search"][-1].get("task") if streams["search"] else None,
                                 max_certified_thermal_excess_C=max((e["thermal_excess_C"] for e in committed), default=None),
                                 max_certified_deadline_excess_ms=max((e["deadline_excess_ms"] for e in committed), default=None),
                                 stats=json.dumps(nat.get("stats", {}), sort_keys=True)))
        cells.append(dict(**meta, order=rc["order"], core=core, cap=rc["bound"], wall_s=rc["wall"],
                          cpu_s=rc["cpu_s"], charged_s=rc["charged"], stop=rc["reason"], outcome=diagnostic,
                          safe=int(bool(best)), first_s=ladder[0]["t"] if ladder else None, last_s=best.get("t"),
                          last_safe_certificate_s=max((e["t"] for e in committed if e["status"] == "SAFE"), default=None),
                          certs=len(committed), excluded_late=sum(1 for e in events if not e["eligible"]),
                          hot_certs=sum(1 for e in committed if e["status"] == "HOT"),
                          **{k: best.get(k) for k in POINT if k != "t"}))
    physical.finish()
    return cells, allcerts, steps, snapshots, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if not (args.root / "formal_account.json").exists():
        parser.error("formal run has not closed")
    cpu, start = time.process_time(), time.perf_counter()
    datasets = [[], [], [], [], []]
    for case in CASES:
        for target, new in zip(datasets, archive_flow(args.root, case)):
            target.extend(new)
        print("archived", case["id"], flush=True)
    cells = datasets[0]
    keys = {(r["case"], r["arm"], r["rep"]) for r in cells}
    assert len(keys) == len(cells)
    missing = [dict(case=obj["id"], arm=a, rep=i) for obj in CASES for a in ARMS for i in (1, 2, 3)
               if (obj["id"], a, i) not in keys]
    for name, rows in zip(("cells", "certificates", "steps", "snapshots", "failures"), datasets):
        table(name, rows, ("case", "arm", "rep", "outcome") if name == "failures" else ("case", "arm", "rep", *POINT))
    table("unstarted", missing, ("case", "arm", "rep"))
    assert len(cells) + len(missing) == 252 and len(datasets[3]) == len(cells) * len(TIMES)
    for pat in ("*.json", "formal/*/*.json", "guards/**/*.json", "preparation/*.json",
                "preflight-*/*.json", "preflight-*/guards/**/*.json", "preflight-*/preparation/*.json",
                "preflight-*/admission/*/receipt.json", "preflight-*/admission/*/stderr.log"):
        for p in args.root.glob(pat):
            archive_file(p, OUT / "audit" / (str(p.relative_to(args.root)) + ".gz"))
    prep_ledger = []
    for run in sorted(args.root.glob("preflight-*")):
        passed_path = run / "admission.json"
        whole = read_json(passed_path) if passed_path.is_file() else {}
        prep = read_json(run / "preparation_account.json") if (run / "preparation_account.json").is_file() else {}
        observed = [read_json(p) for p in run.glob("admission/*/receipt.json")]
        minimum = prep.get("cpu_s", 0.) + sum(o["cpu_s"] for o in observed)
        prep_ledger.append(dict(attempt=run.name,passed=bool(whole.get("passed")),receipts=len(observed),
                                total_cpu_s=whole.get("cpu_s"),total_wall_s=whole.get("wall_s"),
                                observed_cpu_lower_bound_s=minimum))
    table("preflight_resources", prep_ledger, ("attempt","passed","receipts","total_cpu_s","total_wall_s","observed_cpu_lower_bound_s"))
    dump(OUT / "budget.json", dict(registered=252, nominal_core_seconds=15120, started=len(cells), unstarted=len(missing),
        issued_s=sum(r["cap"] for r in cells), charged_s=sum(r["charged_s"] for r in cells),
        actual_wall_sum_s=sum(r["wall_s"] for r in cells), cell_cpu_sum_s=sum(r["cpu_s"] for r in cells),
        formal=read_json(args.root / "formal_account.json"),
        preparation=read_json(args.root / "preparation_account.json") if (args.root / "preparation_account.json").is_file() else None,
        archive_cpu_s=time.process_time()-cpu, archive_wall_s=time.perf_counter()-start))


if __name__ == "__main__":
    main()

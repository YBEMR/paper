"""Validate delivered evidence, compute paired outcomes, and archive the batch."""
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import shutil
from statistics import median
import sys
import tarfile

import numpy as np

from recovery import CAP, SPLIT, mapping

ARTIFACTS = ("plan.json", "certificate.json", "trace.npz")


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
            if line.endswith(b"}\n")]


def write_csv(path, records):
    columns = list(dict.fromkeys(key for rec in records for key in rec))
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        writer.writerows(records)


def extract(folder, point, horizon):
    body = (folder/"plan.json").read_bytes()
    c = read(folder/"certificate.json")
    with np.load(folder/"trace.npz") as data:
        ev = data["events"]
    assert c["plan_sha256"] == point["plan"] == hashlib.sha256(body.strip()).hexdigest()
    assert ev.ndim == 2 and ev.shape[1] == 31 and len(ev)
    assert ev[0, 0] == 0 and ev[-1, 1] == horizon and np.isfinite(ev).all()
    assert np.array_equal(ev[:-1, 1], ev[1:, 0]) and np.all(ev[:, 1] > ev[:, 0])
    m = c["metrics"]
    assert (m["status"], m["min_deadline_slack_ms"], m["E_J"], max(m["peak_hi"])) == (
        point["status"], point["slack"], point["J"], point["peak"])
    assert m["min_deadline_slack_ms"] >= 0 if m["status"] in ("SAFE", "HOT") else True
    assert m["status"] != "SAFE" or max(m["peak_hi"]) <= 80
    return json.loads(body)


def reduce_cell(path, pack):
    r = read(path/"receipt.json")
    case = r["case"]
    ident = f'r{r["rep"]}-{r["arm"]}'
    horizon = r["horizon_ticks"]
    assert r["tail_ms"] == 401 and r["bound"] == CAP
    events = {(stream, e["point"]["plan"], e["t"]): e for stream in ("search", "refine")
              for e in rows(path/(stream+".jsonl")) if e["event"] == "certificate"}
    search_maps = path/"search/physical/evidence"/case
    recovery = rows(path/"recovery.jsonl")
    selection = next((e for e in recovery if e["event"] == "selection"), {})
    seeds = selection.get("seeds", [])
    cutoff = selection.get("until_s", CAP)
    assert len(seeds) <= 3 and len({s["mapping"] for s in seeds}) == len(seeds)
    if recovery:
        assert r["arm"] == "B" and cutoff <= CAP and cutoff-selection["search_stop_s"] <= 5.0000001
    valid = []
    for stamp in rows(path/"delivery.jsonl"):
        name = stamp["stream"]
        t = stamp["t"]
        key = stamp["plan"]
        event = events[name, key, stamp["logged_t"]]
        assert t >= stamp["logged_t"]
        stage = event.get("stage", "search/physical")
        recovered = stage.startswith("recovery/")
        if t > min(CAP, r["wall"], cutoff if recovered else CAP):
            continue
        valid.append(dict(point=event["point"], stage=stage, t=t, recovered=recovered,
                          rank=event.get("rank"), folder=path/stage/"evidence"/case/key))
    valid.sort(key=lambda x: x["t"])
    safe = [d for d in valid if d["point"]["status"] == "SAFE"]
    first = safe[0] if safe else None
    best = None
    for d in safe:
        if best is None:
            best = d
        elif d["recovered"]:
            if (d["point"]["J"], d["point"]["plan"]) < (best["point"]["J"], best["point"]["plan"]):
                best = d
        elif d["point"]["bounds"][1] < best["point"]["bounds"][0]:
            best = d
    if seeds:
        assert not any(d["t"] < SPLIT and not d["recovered"] for d in safe)
    hot = min((d for d in valid if d["point"]["status"] == "HOT" and d["stage"] == "search/physical"),
              key=lambda d: (d["point"]["peak"], d["point"]["J"], d["t"], d["point"]["plan"]), default=None)
    saved = {}

    def archive(stage, folder, point):
        if folder not in saved:
            plan = extract(folder, point, horizon)
            for name in ARTIFACTS:
                pack.add(folder/name, arcname=f"{ident}/{stage}/{point['plan']}/{name}")
            saved[folder] = plan
        return saved[folder]

    for d in (first, best, hot):
        if d is not None:
            archive(d["stage"], d["folder"], d["point"])

    outcomes = []
    attempts = {e["rank"]: e for e in recovery if e["event"] == "attempt"}
    complete = {e["rank"]: e for e in recovery if e["event"] == "complete"}
    outputs = {d["rank"]: d for d in valid if d["recovered"]}
    assert list(attempts) == list(range(1, len(attempts)+1)) and set(outputs) <= set(attempts)
    for rank, seed in enumerate(seeds, 1):
        p = seed["point"]
        before = archive("search/physical", search_maps/p["plan"], p)
        assert hashlib.sha256(mapping(before)).hexdigest() == seed["mapping"]
        output = outputs.get(rank)
        q = output["point"] if output else {}
        if output:
            after = archive(output["stage"], output["folder"], q)
            assert mapping(before) == mapping(after)
            assert output["t"] <= cutoff
        outcomes.append(dict(deadline_ms=r["deadline_ms"], flow=r["flow"], rep=r["rep"], rank=rank,
                             mapping_sha256=seed["mapping"], attempted=rank in attempts,
                             complete=rank in complete, recovered=q.get("status")=="SAFE",
                             before_plan=p["plan"], before_delivery_s=seed["t"],
                             before_peak_C=p["peak"], before_slack_ms=p["slack"], before_energy_J=p["J"],
                             after_plan=q.get("plan"), after_status=q.get("status"),
                             after_peak_C=q.get("peak"), after_slack_ms=q.get("slack"),
                             after_energy_J=q.get("J"), after_delivery_s=output["t"] if output else None,
                             attempt_s=attempts[rank]["t"] if rank in attempts else None,
                             recovery_deadline_s=cutoff))
    for name in ("receipt.json", "start.jsonl", "native.json", "search.jsonl", "refine.jsonl",
                 "recovery.jsonl", "delivery.jsonl", "stderr.log", "ledger.jsonl"):
        file = path/name
        if file.is_file():
            pack.add(file, arcname=f"{ident}/audit/{name}")
    for file in sorted((path/"recovery").glob("map*/events.jsonl")):
        pack.add(file, arcname=f"{ident}/{file.relative_to(path).as_posix()}")

    return dict(deadline_ms=r["deadline_ms"], flow=r["flow"], rep=r["rep"], arm=r["arm"],
                order=r["order"], core=r["core"], input_sha256=r["input_sha256"], reason=r["reason"],
                tail_ms=r["tail_ms"], horizon_ticks=horizon, wall_s=r["wall"],
                charged_s=r["charged"], cpu_s=r["cpu_s"], safe=bool(first),
                first_safe_s=first["t"] if first else None,
                first_safe_plan=first["point"]["plan"] if first else None,
                late_first=bool(first and first["t"] >= SPLIT) if r["arm"] == "A" else None,
                energy_J=best["point"]["J"] if best else None,
                energy_lower_J=best["point"]["bounds"][0] if best else None,
                energy_upper_J=best["point"]["bounds"][1] if best else None,
                final_plan=best["point"]["plan"] if best else None,
                final_peak_C=best["point"]["peak"] if best else None,
                best_hot_C=hot["point"]["peak"] if hot else None,
                final_stage=best["stage"] if best else None, triggered=bool(seeds),
                recovery_attempts=len(attempts), recovery_complete=len(complete),
                recovery_safe=sum(a["recovered"] for a in outcomes),
                certified=len(valid), recovery_cutoff_s=cutoff if seeds else None), outcomes


def compare(cells):
    by = defaultdict(dict)
    for d in cells:
        by[(d["deadline_ms"], d["flow"], d["rep"])][d["arm"]] = d
    pairs, grouped = [], defaultdict(list)
    for (limit, flow, rep), arms in sorted(by.items()):
        a, b = arms["A"], arms["B"]
        assert a["core"] == b["core"] and a["input_sha256"] == b["input_sha256"]
        assert sorted((a["order"], b["order"])) == [2*rep-1, 2*rep]
        D = dict(deadline_ms=limit, flow=flow, rep=rep, first_arm="A" if a["order"] < b["order"] else "B")
        for key in ("safe", "energy_J", "first_safe_s", "final_plan", "final_peak_C", "best_hot_C",
                    "final_stage", "cpu_s", "charged_s", "triggered", "recovery_attempts", "recovery_safe"):
            D[key+"_A"], D[key+"_B"] = a[key], b[key]
        if a["safe"] and b["safe"]:
            D["energy_delta_pct"] = 100*(b["energy_J"]/a["energy_J"]-1)
            D["safe_time_delta_s"] = b["first_safe_s"]-a["first_safe_s"]
            D["certified_energy_change"] = ("B_lower" if b["energy_upper_J"] < a["energy_lower_J"]
                else "B_higher" if b["energy_lower_J"] > a["energy_upper_J"] else "overlap")
        D["A_late_first"] = a["late_first"]
        pairs.append(D)
        grouped[limit, flow].append(D)
    assert len(pairs) == 45
    flows = []
    for (limit, flow), rr in sorted(grouped.items()):
        assert len(rr) == 3 and rr[0]["first_arm"] == rr[2]["first_arm"] != rr[1]["first_arm"]
        row = dict(deadline_ms=limit, flow=flow)
        for arm in ("A", "B"):
            safe = [d for d in rr if d["safe_"+arm]]
            row["safe_"+arm] = len(safe)
            row["reliable_"+arm] = len(safe) == 3
            row["median_energy_J_"+arm] = median(d["energy_J_"+arm] for d in safe) if len(safe)==3 else None
            row["median_first_safe_s_"+arm] = median(d["first_safe_s_"+arm] for d in safe) if safe else None
        if row["reliable_A"] and row["reliable_B"]:
            row["delta_median_energy_pct"] = 100*(row["median_energy_J_B"]/row["median_energy_J_A"]-1)
        flows.append(row)
    return pairs, flows


def main(root, out):
    from present import report
    out.mkdir(parents=True, exist_ok=False)
    evidence = out/"physical"
    evidence.mkdir()
    cells, attempts = [], []
    for flow in sorted((root/"formal").glob("D*/N*")):
        with tarfile.open(evidence/f"{flow.parent.name}-{flow.name}.tar.xz", "w:xz", preset=3) as pack:
            for cell in sorted(flow.iterdir()):
                r, a = reduce_cell(cell, pack)
                cells.append(r)
                attempts.extend(a)
    assert len(cells) == 90
    pairs, flows = compare(cells)
    write_csv(out/"runs.csv", cells)
    write_csv(out/"pairs.csv", pairs)
    write_csv(out/"flows.csv", flows)
    if attempts:
        write_csv(out/"recovery_attempts.csv", attempts)
    else:
        (out/"recovery_attempts.csv").write_text("deadline_ms,flow,rep,rank,attempted,complete,recovered\n")
    resources = read(root/"resources.json")
    resources.update(cell_cpu_s=sum(c["cpu_s"] for c in cells),
                     charged_cell_wall_s=sum(c["charged_s"] for c in cells),
                     treatment={arm: dict(cpu_s=sum(c["cpu_s"] for c in cells if c["arm"] == arm),
                                          charged_s=sum(c["charged_s"] for c in cells if c["arm"] == arm))
                                for arm in ("A", "B")})
    (out/"resources.json").write_text(json.dumps(resources, indent=2)+"\n", encoding="utf-8")
    shutil.copyfile(root/"preflight.json", out/"preflight.json")
    with tarfile.open(evidence/"preflight.tar.xz", "w:xz", preset=3) as pack:
        pack.add(root/"preflight", arcname="preflight")
    report(out, cells, pairs, flows, attempts, resources)
    items = sorted(p for p in out.rglob("*") if p.is_file())
    (out/"SHA256SUMS").write_text("".join(f"{hashlib.file_digest(p.open('rb'), 'sha256').hexdigest()}  "
                                        f"{p.relative_to(out).as_posix()}\n" for p in items),
                                 encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

"""Prove reuse at the solver input boundary or run the bounded solver where needed."""
import argparse
import csv
import gzip
import hashlib
import json
import subprocess
import sys
from algorithm import HERE, PROJECT, read_json, registered_cases, records, delivery


def write_csv(path, rows):
    with path.open("w", encoding="utf8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def source_paths(case):
    cid = case["id"]
    dim = "two" if len(case["counts"][0]) == 2 else "four"
    bounded = PROJECT / f"deadline_quota/results/{dim}/bounded/{cid}.json.gz"
    if cid.startswith("same_flow_"):
        parent = None
    elif dim == "four":
        parent = PROJECT / f"four_task_tight/results/{cid}.json.gz"
    elif case.get("suite") == "tight_holdout":
        parent = PROJECT / f"four_task_tight/results/control_{cid}.json.gz"
    else:
        parent = PROJECT / f"formal_energy/results/{cid}.json.gz"
    return bounded, parent


def hash_menu(menu):
    raw = json.dumps(menu, separators=(",", ":"), default=int).encode()
    return hashlib.sha256(raw).hexdigest()


def row_for(case, result, source, reason, menus):
    from platform_x1 import schedule_hash, np
    assert result["case"] == case
    item = delivery(result)
    assert schedule_hash(np.asarray(item["jobs"])) == item["jobs_hash"]
    cert = item["certificate"] or {}
    if item["winner"]:
        search = item["search"]
        safe = [e["id"] for e in search["events"] if result["certificates"][e["id"]]["safe"]]
        assert item["winner"] == min(safe, key=lambda k: (result["certificates"][k]["J"], k))
        assert item["winner"] == schedule_hash(np.asarray(item["plan"]))
        assert cert["safe"] and cert["slack_ms"] >= 0 and cert["upper"] <= 80 + 1e-7
    if item["search"]:
        assert not item["search"]["timeout"] and item["search"]["certs"] <= 24
    group = "adjacent_deadline" if case["id"].startswith("same_flow_") else case.get("suite",case.get("profile"))
    return dict(case=case["id"], classes=len(case["counts"][0]), panel=group,
                plant=case["plant"], deadline_ms=case["deadline_ms"], jobs=len(item["jobs"]),
                jobs_hash=item["jobs_hash"], status=item["status"], energy_J=cert.get("J"),
                upper_C=cert.get("upper"), slack_ms=cert.get("slack_ms"), cross=cert.get("cross"),
                certificates=(item["search"] or {}).get("certs",0), winner=item["winner"],
                evidence=reason, source=source.relative_to(PROJECT).as_posix(),
                source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                old_menu_hashes=" ".join(x[0] for x in menus),
                final_menu_hashes=" ".join(x[1] for x in menus))


def worker(tag):
    sys.path.insert(0, str(PROJECT / "four_task_tight"))
    from four import formal, x
    rows = []
    for case in registered_cases().values():
        dim = len(case["counts"][0])
        if (case["plant"].split("-")[-1] if dim == 2 else "four") != tag:
            continue
        bounded, parent = source_paths(case)
        old = read_json(parent) if parent else None
        menus = []
        primary = case.get("suite") == "primary"
        # Main-panel controls require menu identity even when a final record exists.
        if dim == 2 and (primary or not bounded.exists()) and old["history"]["safe"]:
            _, entry, ini, history, jobs, H = formal.setup(case)
            assert (x.schedule_hash(jobs), H) == (old["jobs_hash"], old["H_ticks"])
            assert x.np.array_equal(entry, old["entry"]) and x.np.allclose(ini,old["initial_rise_K"])
            for n in case["counts"]:
                args = (tuple(n), case["deadline_ms"]*10, case["tail_ms"]*10, True, tag)
                menus.append(tuple(hash_menu(formal.menu(*args, deadline_bounds=flag)) for flag in (False,True)))
        equal = bool(menus) and all(a == b for a,b in menus)
        if primary and not equal or (not bounded.exists() and old["history"]["safe"] and not equal):
            arms = ("Proposed","Reference-rank","Reference-objective") if primary else ("Proposed",)
            result = next(records([case], arms))
            source = HERE / "results" / (case["id"]+".json.gz")
            source.parent.mkdir(exist_ok=True)
            raw = json.dumps(result, default=x.cm.serial, separators=(",",":"), allow_nan=False).encode()
            source.write_bytes(gzip.compress(raw,mtime=0))
            result = json.loads(raw)
            reason = "bounded_rerun"
            if bounded.exists():
                ref = read_json(bounded)
                assert ref["methods"]["Proposed"] == result["methods"]["Proposed"]
        elif bounded.exists():
            result, source, reason = read_json(bounded), bounded, "bounded_archive"
        else:
            result, source = old, parent
            reason = "identical_ordered_menus" if equal else "invalid_entry_precedes_menu"
        if old:
            assert old["case"] == case and old["jobs_hash"] == result["jobs_hash"]
        rows.append(row_for(case,result,source,reason,menus))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", choices=["E0","EA","EB","four"])
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker)))
        return
    rows = []
    for tag in ("E0","EA","EB","four"):
        proc = subprocess.run([sys.executable,"-X","utf8",__file__,"--worker",tag],
                              capture_output=True,encoding="utf8")
        if proc.returncode:
            raise RuntimeError(proc.stderr)
        rows.extend(json.loads(proc.stdout))
    assert len(rows) == len(registered_cases()) == len({r["case"] for r in rows})
    write_csv(HERE/"regression.csv",rows)


if __name__ == "__main__":
    main()

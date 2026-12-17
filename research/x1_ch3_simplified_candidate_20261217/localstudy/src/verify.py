"""Independently integrate each delivered winner. Uses the pilot/review.py
physical model, with no call to the scheduling or certification routines.
Default input is out/ under localstudy/. Explicit files or
directories replace this list. Non-deliveries are listed, not proved.
"""
import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

BASE = Path(__file__).resolve().parents[1]


def load_review(pilot):
    spec = importlib.util.spec_from_file_location("review", pilot / "review.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(path, row, cases, cache, rv):
    np, require = rv.np, rv.require
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        r = json.load(stream)
    s, d = r["summary"], r["delivery"]
    row.update({k: s.get(k) for k in ("arm", "tag", "status", "winner")})
    require(path.name == f"{s['arm']}--{s['tag']}.json.gz", "arm or tag mismatch")
    require(d["status"] == s["status"] and d.get("winner") == s.get("winner"), "status or winner mismatch")
    if s["status"] != "safe":
        require(d.get("winner") is None and d.get("plan") is None and d.get("certificate") is None,
                "unexpected winner")
        row["result"] = "no_winner"
        return
    c = cases[s["tag"]]
    limit = c["limit_C"]
    require(d["case"] == c and s.get("limit_C", limit) == limit, "registered case mismatch")
    jobs, H = rv.calendar(c)
    h = rv.digest(jobs)
    require(d["H_ticks"] == H and d["jobs_hash"] == h == s.get("jobs_hash", h), "calendar or duration")
    winner, cert = d["winner"], d["certificate"]
    require(d["history"]["safe"] and cert["safe"] and cert.get("unc", 0) == 0, "unsafe or unresolved")
    require(s["J"] == cert["J"] and s["upper_C"] == cert["upper"], "summary energy or bound")
    if "certificates" in r:
        archived = r["certificates"][winner]
        require(all(cert[k] == archived[k] for k in ("safe", "J", "upper")), "certificate mismatch")
    plan = np.asarray(d["plan"])
    require(plan.dtype.kind in "iu" and rv.digest(plan) == winner, "schedule hash")
    if "mapping" in cert:
        digest = hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
        require(digest == cert["mapping"], "mapping hash")
    key = (c["plant"], c.get("ambient_C", 35), c.get("profile"))
    clocks, initial = rv.initial(*key[:2], c["history_period"], c["entry_clock"])
    err = np.max(np.abs(initial - d["initial_rise_K"]))
    require(d["entry"] == clocks and err < rv.TOL, "initial state")
    # Share a recomputation only for identical physical inputs and full schedule.
    token = (key, H, h, winner, tuple(clocks), tuple(initial), limit)
    row["reused"] = int(token in cache)
    if token not in cache:
        dt, codes, switches = rv.ledger(jobs, plan, H, clocks, key)
        cache[token] = (*rv.integrate(key, dt, codes, initial, limit), switches, len(dt))
    energy, peak, upper, reference, splits, switches, events = cache[token]
    row.update(J=energy, peak_C=peak, upper_C=upper, margin_C=limit-upper, init_err=err,
               events=events, splits=splits, switches=switches)
    require(upper <= limit and cert["upper"] <= limit, "temperature limit")
    require(cert.get("switches", switches) == switches, "switch count")
    for field, value, column in [("J", energy, "err_J"), ("upper", upper, "err_upper"),
                                 ("peak", peak, "err_peak"), ("reference_J", reference, "err_ref")]:
        if field in cert:
            row[column] = abs(cert[field] - value)
            require(row[column] < rv.TOL, column)
    row["result"] = "verified"


def main():
    start = time.perf_counter()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs", type=Path, nargs="*", help="individual .json.gz files or their folders")
    ap.add_argument("--pilot", type=Path, default=BASE.parent / "pilot", help="folder with review.py and algorithm/")
    ap.add_argument("--out", "-o", type=Path, help="write CSV here, default stdout")
    args = ap.parse_args()
    paths = args.inputs or [BASE / "out"]
    files = []
    for p in paths:
        if p.is_dir():
            files.extend(sorted(p.glob("*.json.gz")))
        elif p.is_file():
            files.append(p)
        elif args.inputs:
            ap.error(f"missing input {p}")
    if not files:
        ap.error("no receipts")
    rv = load_review(args.pilot)
    cases = json.loads((args.pilot / "algorithm" / "cases.json").read_text(encoding="utf-8"))
    if (args.pilot / "extra.json").is_file():
        cases.update(json.loads((args.pilot / "extra.json").read_text(encoding="utf-8")))
    rows, cache, seen = [], {}, set()
    cases.update(json.loads((BASE/'extra.json').read_text()))
    cases.update(json.loads((BASE/'novel.json').read_text()))
    cases.update(json.loads((BASE/'probes.json').read_text()))
    for f in files:
        row = {"file": f.name}
        try:
            rv.require(f.name not in seen, "duplicate arm and tag")
            seen.add(f.name)
            check(f, row, cases, cache, rv)
        except Exception as ex:
            row.update(result="failed", error=f"{type(ex).__name__}: {ex}")
        rows.append(row)
    columns = ("file arm tag status winner result reused J peak_C upper_C margin_C events switches "
               "splits init_err err_J err_peak err_upper err_ref error").split()
    out = args.out.open("w", encoding="utf-8-sig", newline="") if args.out else sys.stdout
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    if args.out:
        out.close()
    stats = {k: sum(r["result"] == k for r in rows) for k in ("verified", "no_winner", "failed")}
    errs = [r["err_J"] for r in rows if r["result"] == "verified"]
    print(dict(stats, unique_integrations=len(cache), max_err_J=max(errs, default=None),
               seconds=round(time.perf_counter()-start, 2)), file=sys.stderr)
    return int(stats["failed"] > 0)


if __name__ == "__main__":
    sys.exit(main())

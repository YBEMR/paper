"""Verify raw receipt identity, computed options, exact plans and certification outputs."""
import argparse
import hashlib
import json

import numpy as np

from run_audit import HERE, META, study
from summarize import read_receipts


def validate(panel, complete):
    records = read_receipts(panel, META["revision"])
    cases = {tag: (case, digest) for tag, case, digest in study(panel)}
    if complete and len(records) != 2 * len(cases):
        raise ValueError(f"Expected {2 * len(cases)} records, found {len(records)}")
    impl = {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("independent.py", "run_audit.py", "protocol.json", "runtime_files.json")}
    plans = 0
    for (tag, method), r in records.items():
        case, expected = cases[tag]
        assert r["case"] == case and r["expected"] == expected and r["hashes"] == impl
        if r["status"] in ("program_error", "process_timeout"):
            continue
        assert expected is None or r["jobs_hash"] == expected
        assert np.isfinite(r["complete_s"]) and r["process_wall_s"] > 0
        if r["status"] == "proven_infeasible":
            assert r["witness"]["status"] == r["status"]
        if r["status"] == "invalid_history":
            assert not r["history"]["safe"] or r["history"]["entry_peak"] > case["limit_C"]
        recorded = r.get("checked_plans", {})
        cert = {a["plan_hash"]: a["certificate"] for a in r["arms"] if "plan_hash" in a}
        assert set(recorded) == set(cert) and len(cert) == r["certificates"]
        for digest, plan in recorded.items():
            arr = np.asarray(plan, dtype="<i8")
            assert arr.shape == (r["requests"], 3)
            assert hashlib.sha256(arr.tobytes()).hexdigest() == digest
            results = cert[digest]
            assert np.isfinite(results["J"]) and results["J"] >= 0
            assert results["peak"] <= results["upper"]+1e-7
            if results["safe"]:
                assert results["upper"] <= case["limit_C"]+1e-7
            plans += 1
        safe = [digest for digest, v in cert.items() if v["safe"]]
        if r["status"] == "safe":
            winner = min(safe, key=lambda a: (cert[a]["J"], a))
            assert r["winner"] == winner and r["certificate"] == cert[winner]
            assert r["certificate"]["J"] == r["J"] and r["first_safe_s"] <= r["complete_s"]
        else:
            assert not safe and r["winner"] is None and r["first_safe_s"] is None
    return dict(subject=META["subject"], protocol_revision=META["revision"], panel=panel,
                expected_receipts=len(cases)*2, verified_receipts=len(records), verified_plan_hashes=plans)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-formal-complete", action="store_true")
    args = parser.parse_args()
    reports = [validate("development", True), validate("formal", args.require_formal_complete)]
    out = json.dumps(reports, ensure_ascii=False, indent=2)+"\n"
    (HERE / "tables/receipt_integrity.json").write_text(out, encoding="utf-8")
    print(out)

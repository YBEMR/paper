"""Check the F-QLDP batch, its QLDP base, or an explicitly requested old route."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
REGISTRY = HERE.parents[1] / "FORMAL_ALGORITHMS.json"


def require(ok, message):
    if not ok:
        raise SystemExit("BLOCKED: " + message)


def sources(root, row, pin=None):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE
        ).strip()

    head = git("rev-parse", "--verify", "HEAD")
    require(not pin or head == pin, f"expected {pin}, found {head}")
    require(row["entry"] in row["source_blobs"], "unregistered entry")
    for path, expected in row["source_blobs"].items():
        require(git("rev-parse", "--verify", "HEAD:" + path) == expected
                and git("hash-object", "--no-filters", "--", path) == expected, path)
    return head


def verify(root, row, base, lean, exact):
    require(lean and exact, "supply --lean-checkout and --exact-checkout or LEAN_ROOT and EXACT_ROOT")
    expected = {
        "id": "F-QLDP", "name": "F-QLDP", "variant": "Freq2", "formal_arm": "Freq2",
        "base_algorithm": "QLDP", "base_commit": base["algorithm_commit"], "base_arm": "Lean",
        "batch_arms": ["F4", "AS2", "Freq2"], "arm_is_cli_option": False,
        "beam_width": 384, "max_timing_checks": 384, "search_limit_s": 600,
        "max_joint_mappings": 4, "stop_after_mappings_if_tuned_feasible": 2,
        "evaluate_initial_if_no_tuned_feasible": True, "frequency_index_radius": 2,
        "time_grid_ms": 0.1, "time_stride_ticks": 1, "bidirectional_window": False,
        "temperature_limit_C": 80,
    }
    for key, value in expected.items():
        require(row[key] == value, f"registry mismatch: {key}")
    batch = row["evidence"]["holdout"]
    require(batch["commit"] == row["algorithm_commit"], "wrong holdout commit")
    for key, name in (("entry", "runner.py"), ("launch", "launch.sh"), ("retime", "reduced.py"),
                      ("manifest", "manifest.json"), ("base_receipt", "identity.json")):
        require(row[key] == batch["directory"] + "/" + name
                and row[key] in row["source_blobs"], f"unbound {key}")
    head = sources(root, row, row["algorithm_commit"])
    raw = (root / row["manifest"]).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == batch["manifest_sha256"], "input digest")
    manifest = json.loads(raw)
    tags = {x["tag"] for x in manifest["thermal"] + manifest["layout"]}
    require(manifest["arms"] == row["batch_arms"] and manifest["seed"] == batch["seed"]
            and set(manifest["cases"]) == tags and len(tags) == batch["n"] == 1850
            and all(c["limit_C"] == row["temperature_limit_C"] for c in manifest["cases"].values()),
            "wrong arms, seed, inputs or temperature limit")
    # The unqualified Chapter 3 check reproduces the original Lean receipt.
    receipt = json.loads(subprocess.check_output([
        sys.executable, "-I", "-S", "-B", str(HERE / "check_ch3.py"),
        "--checkout", str(lean), "--exact-checkout", str(exact), "--arm", row["base_arm"]
    ]))
    require(base["id"] == row["base_algorithm"] and receipt["algorithm_commit"] == row["base_commit"]
            and receipt == json.loads((root / row["base_receipt"]).read_bytes()), "QLDP identity")
    return dict(passed=True, id=row["id"], arm=row["formal_arm"], execution_base=head,
                entry=row["entry"], checked_files=len(row["source_blobs"]), cases=len(tags),
                base_algorithm=base["id"], base_receipt=receipt,
                runtime_binding_and_admission="REQUIRED_SEPARATELY")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkout", type=Path, required=True)
    p.add_argument("--lean-checkout", type=Path, default=os.environ.get("LEAN_ROOT"))
    p.add_argument("--exact-checkout", type=Path, default=os.environ.get("EXACT_ROOT"))
    p.add_argument("--algorithm", default="F-QLDP")
    p.add_argument("--arm", help="Expected record label, not a solver switch")
    args = p.parse_args()
    registry = json.loads(REGISTRY.read_bytes())
    row = registry["chapter4"]
    require(row["status"] == "official" and row["id"] == "F-QLDP", "no approved F-QLDP")
    root = args.checkout.resolve()
    if args.algorithm == row["id"]:
        require(args.arm in (None, row["formal_arm"]), "expected Freq2")
        result = verify(root, row, registry["chapter3"], args.lean_checkout, args.exact_checkout)
    else:
        old = row["archived_versions"].get(args.algorithm)
        require(old and old["status"] == "superseded" and old["dispatch_arm"] == "C"
                and args.arm in (None, old["formal_arm"]), "unknown historical algorithm or arm")
        result = dict(passed=True, id=old["id"], status=old["status"], refs=old["refs"],
                      execution_base=sources(root, old), source_blobs=old["source_blobs"])
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, KeyError, ValueError, TypeError) as exc:
        raise SystemExit(f"BLOCKED: {exc}") from exc

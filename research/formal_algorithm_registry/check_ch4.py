"""Check F-QLDP (P-Full), its pinned dependencies, or an explicit historical version."""
import argparse
import hashlib
import json
import lzma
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


def check_lean(lean, exact, arm, *args):
    return json.loads(subprocess.check_output([
        sys.executable, "-I", "-S", "-B", str(HERE / "check_ch3.py"),
        "--checkout", str(lean), "--exact-checkout", str(exact), "--arm", arm, *args
    ]))


def verify_freq2(root, row, base, lean, exact):
    """Keep the original receipt for comparison with the frozen support checkout."""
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
    receipt = check_lean(lean, exact, row["base_arm"])
    require(base["id"] == row["base_algorithm"] and receipt["algorithm_commit"] == row["base_commit"]
            and receipt == json.loads((root / row["base_receipt"]).read_bytes()), "QLDP identity")
    return dict(passed=True, id=row["id"], arm=row["formal_arm"], execution_base=head,
                entry=row["entry"], checked_files=len(row["source_blobs"]), cases=len(tags),
                base_algorithm=base["id"], base_receipt=receipt,
                runtime_binding_and_admission="REQUIRED_SEPARATELY")


def verify_full(root, row, base, lean, exact, fast):
    require(fast, "supply --fast-checkout or FAST_ROOT for the shared mapping stream")
    batch = row["evidence"]["holdout"]
    folder = "research/x1_ch4_full_generalization_20261228"
    radius = "research/x1_ch4_radius_20261228"
    potential = "research/x1_ch4_potential_20261228"
    fixed = "research/x1_ch4_fixed2_20261228"
    expected = {
        "name": "F-QLDP", "variant": "P-Full", "formal_arm": "Full",
        "base_algorithm": "QLDP", "base_commit": base["algorithm_commit"], "base_arm": "Lean",
        "batch_arms": ["QLDP", "Full"], "arm_is_cli_option": False,
        "beam_width": 384, "max_timing_checks": 384, "search_limit_s": 600,
        "max_joint_mappings": 4, "max_refined_mappings": 2, "adaptive_stop": False,
        "screening_rule": {"only_above": 2, "time_grid_ms": 0.5, "anchor": "initial_completion",
                           "frequency_index_radius": 2, "objective": "min_sum_estimated_GPU_NPU_energy_J",
                           "tie_break": "round_10_decimals_then_original_order", "backtrack": False},
        "frequency_index_radius": None, "time_grid_ms": 0.1, "time_stride_ticks": 1,
        "bidirectional_window": False, "evaluation": "refined_only",
        "evaluate_initial_if_no_tuned_feasible": False, "temperature_limit_C": 80,
        "entry": folder + "/run.py", "launch": folder + "/launch.sh",
        "protocol": folder + "/protocol.py", "solver": radius + "/run.py",
        "screening": potential + "/run.py", "score": potential + "/score.py",
        "retime": base["native"]["implementation"], "retime_checkout": "LEAN_ROOT",
        "manifest": folder + "/manifest.json.xz", "base_receipt": folder + "/id3.json",
    }
    for key, value in expected.items():
        require(row[key] == value, f"registry mismatch: {key}")
    require(batch["directory"] == folder and batch["commit"] == row["algorithm_commit"]
            and row["retime"] in base["native"]["source_blobs"], "wrong batch or retimer")
    support = row["support"]
    old = row["archived_versions"]["Freq2"]
    require(old["status"] == "superseded" and support["archived_variant"] == "Freq2"
            and support["commit"] == old["algorithm_commit"] and support["checkout"] == "FAST_ROOT"
            and support["receipt"] == folder + "/id4.json", "wrong support version")
    paths = {row[k] for k in ("entry", "launch", "protocol", "solver", "screening", "score",
                              "manifest", "base_receipt")}
    paths.update({fixed + "/run.py", fixed + "/design.py", support["receipt"]})
    paths.update(folder + "/" + f for f in ("plan.json", "generate.py", "check.py", "bundle.py",
                                             "design.sha256", "SHA256SUMS"))
    require(paths == set(row["source_blobs"]), "incomplete batch binding")
    for key, path in (("R_DIR", radius), ("P_DIR", potential), ("C_DIR", fixed)):
        if os.getenv(key):
            require(Path(os.environ[key]).resolve() == root / path, f"unexpected {key} override")
    head = sources(root, row, row["algorithm_commit"])
    plan = json.loads((root / folder / "plan.json").read_bytes())
    raw = lzma.decompress((root / row["manifest"]).read_bytes())
    require(hashlib.sha256(raw).hexdigest() == batch["manifest_sha256"] == plan["input_json_sha256"],
            "input digest")
    data = json.loads(raw)
    cases = data["cases"]
    meta = data["meta"]
    tags = {x["tag"] for x in data["thermal"] + data["layout"]}
    require(data["arms"] == row["batch_arms"] == plan["versions"]
            and data["seed"] == batch["seed"] == plan["seed_fresh"]
            and data["hot_seed"] == batch["hot_seed"] == plan["seed_hot"]
            and set(meta) == set(cases) and len(cases) == batch["n"] == 2600
            and tags == {t for t in meta if meta[t]["group"] == "fresh"}
            and len(tags) == batch["fresh"] == plan["fresh"] == 1850
            and sum(m["group"] == "hot" for m in meta.values()) == batch["hot"] == plan["hot"] == 750
            and not (data["overlap_inputs"] or data["overlap_projected"])
            and all(c["limit_C"] == row["temperature_limit_C"] for c in cases.values()),
            "wrong arms, seeds, inputs or temperature limit")
    shared = verify_freq2(fast.resolve(), old, base, lean, exact)
    require(shared == json.loads((root / support["receipt"]).read_bytes()), "support receipt")
    receipt = check_lean(lean, exact, row["base_arm"], "--algorithm", "QLDP")
    require(receipt == json.loads((root / row["base_receipt"]).read_bytes()), "QLDP identity")
    return dict(passed=True, id=row["id"], variant=row["variant"], arm=row["formal_arm"],
                status=row["status"], execution_base=head, entry=row["entry"], cases=len(cases),
                checked_files=len(paths), support_commit=shared["execution_base"],
                checked_support_files=shared["checked_files"], base_algorithm=base["id"],
                base_receipt=receipt, runtime_binding_and_admission="REQUIRED_SEPARATELY")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkout", type=Path, required=True)
    p.add_argument("--lean-checkout", type=Path, default=os.environ.get("LEAN_ROOT"))
    p.add_argument("--exact-checkout", type=Path, default=os.environ.get("EXACT_ROOT"))
    p.add_argument("--fast-checkout", type=Path, default=os.environ.get("FAST_ROOT"))
    p.add_argument("--algorithm", default="F-QLDP", help="F-QLDP (P-Full), Freq2 or ch4-early-direct-v1")
    p.add_argument("--arm", help="Expected record label, not a solver switch")
    args = p.parse_args()
    registry = json.loads(REGISTRY.read_bytes())
    row = registry["chapter4"]
    require(row["status"] == "official" and row["id"] == "F-QLDP", "no approved F-QLDP")
    root = args.checkout.resolve()
    if args.algorithm == row["id"]:
        require(args.arm in (None, row["formal_arm"]), "expected Full; use --algorithm Freq2 for history")
        result = verify_full(root, row, registry["chapter3"], args.lean_checkout, args.exact_checkout,
                             args.fast_checkout)
    elif args.algorithm == "Freq2":
        old = row["archived_versions"]["Freq2"]
        require(old["status"] == "superseded" and args.arm in (None, "Freq2"), "expected archived Freq2")
        result = verify_freq2(root, old, registry["chapter3"], args.lean_checkout, args.exact_checkout)
        result.update(status=old["status"], variant=old["variant"])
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
    except (OSError, subprocess.CalledProcessError, KeyError, ValueError, TypeError, lzma.LZMAError) as exc:
        raise SystemExit(f"BLOCKED: {exc}") from exc

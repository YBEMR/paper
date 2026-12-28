"""Check the static identity of a registered Chapter 3 checkout without running it."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


REGISTRY = Path(__file__).resolve().parents[2] / "FORMAL_ALGORITHMS.json"


def git(checkout, *args):
    return subprocess.check_output(
        ["git", "-C", str(checkout), *args], text=True, stderr=subprocess.PIPE
    ).strip()


def check_sources(checkout, entry):
    head = git(checkout, "rev-parse", "--verify", "HEAD")
    if head != entry["commit"]:
        raise SystemExit(f"BLOCKED: require checkout at {entry['commit']}; found {head}")
    hashes = entry["source_blobs"]
    if not hashes or entry["entry"] not in hashes:
        raise SystemExit("BLOCKED: missing registered source blobs or entry")
    for rel, expected in hashes.items():
        committed = git(checkout, "rev-parse", "--verify", f"HEAD:{rel}")
        actual = git(checkout, "hash-object", "--no-filters", "--", rel)
        if committed != expected or actual != expected:
            raise SystemExit(f"BLOCKED: source mismatch: {rel}")
    return head


def check_profile(checkout, config):
    profile = json.loads((checkout / config["frozen_profile"]).read_text(encoding="utf-8"))
    reference = config["reference"]
    expected = {
        "algorithm": config["id"],
        "map_rule": config["native"]["arm"],
        "max_checks": config["max_timing_checks"],
        "capacities_ticks": config["capacities_ticks"],
        "search_limit_s": config["search_limit_s"],
        "reference_map_rule": reference["arm"],
        "reference_checks": reference["max_timing_checks"],
    }
    for key, value in expected.items():
        if profile.get(key) != value:
            raise SystemExit(f"BLOCKED: frozen profile disagrees with registry: {key}")


def check_exact_dependencies(checkout, config, entry):
    """Check the prepared copies against the manifest pinned by source_blobs."""
    upstream = entry["upstream"]
    prepared = checkout / upstream["prepared_directory"]
    manifest = checkout / upstream["manifest"]
    rows = manifest.read_text(encoding="utf-8").splitlines()
    if not rows:
        raise SystemExit("BLOCKED: empty upstream manifest")
    seen = set()
    for line in rows:
        expected, rel = line.split("  ", 1)
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts or rel in seen:
            raise SystemExit(f"BLOCKED: invalid upstream manifest path: {rel}")
        seen.add(rel)
        actual = hashlib.sha256((prepared / path).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit(f"BLOCKED: prepared upstream dependency mismatch: {rel}")

    profile = json.loads((checkout / upstream["profile"]).read_text(encoding="utf-8"))
    expected_profile = {
        "capacities_ticks": config["capacities_ticks"],
        "max_checks": config["max_timing_checks"],
        "search_limit_s": config["search_limit_s"],
        "max_construct_seeds": config["max_construct_seeds"],
        "max_joint_mappings": config["max_joint_mappings"],
        "recipes_per_clock_pair": config["recipes_per_clock_pair"],
    }
    for key, value in expected_profile.items():
        if profile.get(key) != value:
            raise SystemExit(f"BLOCKED: Exact upstream profile disagrees with registry: {key}")
    return len(seen)


def check_lean(checkout, config, exact, exact_root):
    """D285 batch 2 binds its own selection rules to a separate Exact worktree."""
    entry = config["native"]
    if (entry["commit"] != config["algorithm_commit"] or entry["arm"] != "Lean"
            or entry["batch"] != 2 or entry["arm_is_cli_option"]
            or entry["base_algorithm"] != exact["id"] or exact["id"] != "MixedPrefixExact"
            or entry["base_commit"] != exact["native"]["commit"]):
        raise SystemExit("BLOCKED: Lean entry or Exact base mismatch")
    for key in ("manifest", "dispatch", "worker", "implementation"):
        if entry[key] not in entry["source_blobs"]:
            raise SystemExit(f"BLOCKED: unpinned Lean {key}")
    manifest = json.loads((checkout / entry["manifest"]).read_bytes())
    fields = ("menu", "front", "select", "width", "dp", "diverse", "independent")
    expected = [entry["choice"][key] for key in fields]
    if (manifest["extra"]["Lean"] != expected
            or expected != ["Quota", "R", "First", 4, "Init", True, False]
            or entry["controls"] != {"ind": "I_Lean", "ref": "R_Lean"}
            or any(manifest[k]["Lean"] != v for k, v in entry["controls"].items())):
        raise SystemExit("BLOCKED: wrong Lean selection or controls")
    # The original library still computes five buckets. Lean uses only the
    # template-wide extrema, and never fills the old pool of twenty seeds.
    limits = {
        "beam_width": 384, "max_timing_checks": 384, "search_limit_s": 600,
        "capacities_ticks": [10000], "phase_patterns": 4, "recipes_per_clock_pair": 3,
        "fallback_only_if_scene_empty": True, "fallback_width": 2,
        "max_construct_seeds": 4, "max_joint_mappings": 4,
        "max_distinct_certificates": 8, "evaluate_before_and_after": True,
    }
    for key, value in limits.items():
        if config.get(key) != value:
            raise SystemExit(f"BLOCKED: Lean registry mismatch: {key}")
    base = exact["native"]
    check_sources(exact_root, base)
    count = check_exact_dependencies(exact_root, exact, base)
    return {
        "batch": entry["batch"], "choice": entry["choice"], "arm_is_cli_option": False,
        "base_algorithm": exact["id"], "base_commit": base["commit"],
        "checked_base_files": len(base["source_blobs"]),
        "upstream_commit": base["upstream"]["commit"], "checked_prepared_dependencies": count,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path, help="Experiment worktree root")
    parser.add_argument("--exact-checkout", type=Path,
                        help="Prepared Exact base worktree for Lean (default: EXACT_ROOT)")
    parser.add_argument("--algorithm", help="Registry ID, defaulting to the current official version")
    parser.add_argument("--entry", choices=("native", "reference", "formal"), default="native")
    parser.add_argument("--arm", help="Declare the actual option for comparison with the registry")
    args = parser.parse_args()

    official = json.loads(REGISTRY.read_text(encoding="utf-8"))["chapter3"]
    if (official["status"] != "official" or official["id"] != "QLDP"
            or official["name"] != "QLDP" or official["implementation_id"] != "MixedPrefixLean"):
        parser.error("No approved chapter 3 algorithm")
    config = official
    if args.algorithm not in (None, official["id"], official["implementation_id"]):
        config = official["archived_versions"].get(args.algorithm)
        if config is None or config["status"] != "superseded":
            parser.error(f"Unknown or unavailable chapter 3 algorithm: {args.algorithm!r}")

    entry = config.get(args.entry)
    if entry is None:
        parser.error(f"Entry {args.entry!r} is not registered for {config['id']!r}")
    entry_status = config["status"]
    if args.entry == "reference":
        entry_status = entry["status"]
        entry = {**config["native"], **entry}
    if args.arm is not None and args.arm != entry["arm"]:
        parser.error(f"Wrong arm for {args.entry}; require {entry['arm']!r}")

    checkout = args.checkout.resolve()
    head = check_sources(checkout, entry)
    prepared_count = None
    extra = {}
    if config is official:
        base_path = args.exact_checkout or os.environ.get("EXACT_ROOT")
        if not base_path:
            parser.error("Lean requires --exact-checkout or EXACT_ROOT for the prepared Exact base")
        exact = official["archived_versions"]["MixedPrefixExact"]
        extra = check_lean(checkout, config, exact, Path(base_path).resolve())
    elif "upstream" in entry:
        prepared_count = check_exact_dependencies(checkout, config, entry)
    elif "frozen_profile" in config:
        check_profile(checkout, config)

    result = {
        "static_version_check": "PASS",
        "algorithm_id": config["id"],
        "algorithm_status": config["status"],
        "algorithm_commit": config["algorithm_commit"],
        "registered_entry_commit": entry["commit"],
        "execution_commit": head,
        "entry": entry["entry"],
        "entry_kind": args.entry,
        "entry_status": entry_status,
        "arm": entry["arm"],
        "checked_files": len(entry["source_blobs"]),
        "runtime_binding_and_admission": "REQUIRED_SEPARATELY",
    }
    if "cli_args" in entry:
        result["cli_args"] = entry["cli_args"]
    if "max_timing_checks" in config:
        result["max_timing_checks"] = entry.get("max_timing_checks", config["max_timing_checks"])
    if prepared_count is not None:
        result["upstream_commit"] = entry["upstream"]["commit"]
        result["checked_prepared_dependencies"] = prepared_count
        result["arm_is_cli_option"] = entry["arm_is_cli_option"]
    # Frozen launch scripts compare the entire default receipt to identity.json.
    # Explicit --algorithm QLDP reports the public ID and the implementation ID.
    if config is official:
        if args.algorithm == official["id"]:
            result["implementation_id"] = official["implementation_id"]
        else:
            result["algorithm_id"] = official["implementation_id"]
    result.update(extra)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, KeyError, ValueError, TypeError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            details = exc.stderr.strip() or str(exc)
        else:
            details = str(exc)
        raise SystemExit(f"BLOCKED: {details}") from exc

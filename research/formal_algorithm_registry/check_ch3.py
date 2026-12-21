"""Check the static identity of a registered Chapter 3 checkout without running it."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


REGISTRY = Path(__file__).resolve().parents[2] / "FORMAL_ALGORITHMS.json"


def git(checkout, *args):
    return subprocess.check_output(
        ["git", "-C", str(checkout), *args], text=True, stderr=subprocess.PIPE
    ).strip()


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path, help="Experiment worktree root")
    parser.add_argument("--algorithm", help="Registry ID, defaulting to the current official version")
    parser.add_argument("--entry", choices=("native", "reference", "formal"), default="native")
    parser.add_argument("--arm", help="Declare the actual option for comparison with the registry")
    args = parser.parse_args()

    official = json.loads(REGISTRY.read_text(encoding="utf-8"))["chapter3"]
    if official["status"] != "official":
        parser.error("No approved chapter 3 algorithm")
    config = official
    if args.algorithm is not None and args.algorithm != official["id"]:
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
    head = git(checkout, "rev-parse", "--verify", "HEAD")
    if head != entry["commit"]:
        raise SystemExit(f"BLOCKED: require checkout at {entry['commit']}; found {head}")
    hashes = entry["source_blobs"]
    if not hashes:
        raise SystemExit("BLOCKED: no registered source blobs")
    for rel, expected in hashes.items():
        committed = git(checkout, "rev-parse", "--verify", f"HEAD:{rel}")
        actual = git(checkout, "hash-object", "--no-filters", "--", rel)
        if committed != expected or actual != expected:
            raise SystemExit(f"BLOCKED: source mismatch: {rel}")
    prepared_count = None
    if "upstream" in entry:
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
        "checked_files": len(hashes),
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
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            details = exc.stderr.strip() or str(exc)
        else:
            details = str(exc)
        raise SystemExit(f"BLOCKED: {details}") from exc

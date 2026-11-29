"""Read-only static version gate for the registered chapter 3 entries.

Run from the main registry checkout with --checkout pointing to the experiment
worktree. This does not import the solver, validate runtime bindings, or run it.
"""
import argparse
import json
from pathlib import Path
import subprocess

REGISTRY = Path(__file__).resolve().parents[2] / "FORMAL_ALGORITHMS.json"


def git(checkout, *args):
    return subprocess.check_output(
        ["git", "-C", str(checkout), *args], text=True
    ).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--entry", required=True, choices=("native", "formal"))
    parser.add_argument("--arm", required=True)
    args = parser.parse_args()
    config = json.loads(REGISTRY.read_text(encoding="utf-8"))["chapter3"]
    if config["status"] != "official":
        parser.error("No approved chapter 3 algorithm")
    entry = config[args.entry]
    if args.arm != entry["arm"]:
        parser.error(f"Wrong arm for {args.entry}; require {entry['arm']!r}")
    checkout = args.checkout.resolve()
    head = git(checkout, "rev-parse", "HEAD")
    for rel, expected in entry["source_blobs"].items():
        committed = git(checkout, "rev-parse", f"HEAD:{rel}")
        actual = git(checkout, "hash-object", "--no-filters", "--", rel)
        if committed != expected or actual != expected:
            raise SystemExit(f"BLOCKED: source mismatch: {rel}")
    print(json.dumps({
        "static_version_check": "PASS",
        "algorithm_id": config["id"],
        "algorithm_commit": config["algorithm_commit"],
        "registered_entry_commit": entry["commit"],
        "execution_commit": head,
        "entry": entry["entry"],
        "arm": args.arm,
        "checked_files": len(entry["source_blobs"]),
        "runtime_binding_and_admission": "REQUIRED_SEPARATELY",
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

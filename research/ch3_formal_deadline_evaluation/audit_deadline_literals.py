"""Inventory time constants in the published Python/DP runtime before parameter binding."""
import ast
import csv
import hashlib
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent / "ch3_formal_energy_evaluation/config/runtime_layout.json"
TIME_CONSTANT = re.compile(r"(?<![\w.])(?:2999|3000|3010|300|301|13000|13010|1\.3|0\.3|\.3)(?![\w.])")


def enclosing(scopes, line):
    containing = [s for s in scopes if s.lineno <= line <= s.end_lineno]
    return ".".join(n.name for n in sorted(containing, key=lambda n:n.lineno))


def main():
    roots = {"scratch": Path(os.environ["FAST_SCRATCH"]), "transfer": Path(os.environ["TRANSFER_ROOT"])}
    rows = []
    for item in json.loads(LAYOUT.read_bytes()):
        p = roots[item["area"]] / item["destination"]
        if p.suffix not in (".py", ".cpp"):
            continue
        raw = p.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == item["sha256"], p
        source = raw.decode("utf8")
        scopes = [n for n in ast.walk(ast.parse(source)) if isinstance(n,(ast.FunctionDef, ast.ClassDef))] if p.suffix == ".py" else []
        for lineno, line in enumerate(source.splitlines(), 1):
            if TIME_CONSTANT.search(line):
                rows.append((item["area"], item["destination"], item["sha256"], lineno,
                             enclosing(scopes, lineno), line.strip()))
    with (HERE / "config/frozen_time_literals.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(("area","path","source_sha256","line","scope","frozen_statement"))
        w.writerows(rows)
    print(f"{len(rows)} source lines; includes experiment harnesses, diagnostics and unrelated numeric constants.")


if __name__ == "__main__":
    main()

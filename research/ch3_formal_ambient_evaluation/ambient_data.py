"""Source identity, table I/O and immutable definitions shared by ambient analysis."""
from pathlib import Path
import csv
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "ch3_formal_energy_evaluation"
sys.path.insert(0, str(PREVIOUS))
import formal_data as previous

OUT = HERE / "results"
TABLES = OUT / "tables"
OLD = "b7998513e9712775dfe8e26723ff00dd37eac2d9"
ARMS, CASES, PARTS, PEAKS, TIMES = previous.ARMS, previous.CASES, previous.PARTS, previous.PEAKS, previous.TIMES
TEMPS = (25,35,45)
BASE_TABLES = ("cells","certificates","steps","snapshots","failures","unstarted","flow_results",
               "representatives","flow_pairs","comparisons","methods","coverage","strata","paired_components",
               "stage_ledger","stage_totals","failure_summary")


def read_csv(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def data(name):
    return read_csv(TABLES/(name+".csv"))


def save_table(path,rows,fallback):
    fields = list(dict.fromkeys(k for row in rows for k in row)) or list(fallback)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf8") as f:
        out=csv.DictWriter(f,fields,lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def write(name,rows,fallback):
    save_table(TABLES/(name+".csv"),rows,fallback)


def read_json(path):
    return json.loads(path.read_bytes())


def json_out(path,obj):
    previous.dump(path,obj)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def eligible35():
    decision=read_json(HERE/"config/reuse35_decision.json")
    assert type(decision["eligible"]) is bool and decision["source_commit"]==OLD
    return decision["eligible"]


def ok_pair(a,b):
    return 35 not in (a,b) or eligible35()


def case_at(case, temp):
    assert case["case"].endswith("_T35") and temp in TEMPS
    return dict(case,case=case["case"][:-2]+str(temp),ambient=temp)


def fieldnames(path):
    with path.open(encoding="utf8",newline="") as f:
        return next(csv.reader(f))


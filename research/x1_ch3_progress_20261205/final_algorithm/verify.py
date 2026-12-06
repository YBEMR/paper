"""Check the public interface and the provenance of the consolidated comparison."""
import csv
import hashlib
import json
from algorithm import HERE, PROJECT, registered_cases, read_json, solve


def main():
    cases = registered_cases()
    with (HERE/"regression.csv").open(encoding="utf8", newline="") as table:
        rows = {row["case"]: row for row in csv.DictReader(table)}
    assert rows.keys() == cases.keys()
    for cid, row in rows.items():
        path = PROJECT/row["source"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["source_sha256"]
    checks = []
    for cid in ("PLLI","D1_25","S1_3","T1_4","balanced_hot","added_hot_dla_low","tight"):
        got = solve(cases[cid])
        record = read_json(PROJECT/rows[cid]["source"])
        key = record["methods"].get("Proposed",{}).get("winner")
        assert got["status"] == rows[cid]["status"] and got["winner"] == key
        assert got["jobs"] == record["jobs"] and got["jobs_hash"] == record["jobs_hash"]
        assert got["history"] == record["history"] and got["initial_rise_K"] == record["initial_rise_K"]
        assert got["plan"] == record["plans"].get(key)
        assert got["certificate"] == record["certificates"].get(key)
        assert got["search"] == record["methods"].get("Proposed")
        if cid == "tight":
            assert got["diagnosis"] == record["deadline_diagnosis"]
            window = got["diagnosis"]["first_overloaded_interval"]
            assert window["demand"] > window["end"] - window["start"] == window["capacity"]
            assert sum(t["fastest_required_device_ticks"] for t in window["tasks"]) == window["demand"]
        checks.append(dict(case=cid,status=got["status"],winner=key))
    (HERE/"verification.json").write_text(json.dumps(dict(source_rows=len(rows),public_interface=checks),
                                                    indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    main()

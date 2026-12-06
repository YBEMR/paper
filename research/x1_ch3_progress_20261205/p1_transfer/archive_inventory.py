"""Inventory the unmodified two-task formal X1 archive, including rejected entries."""
import gzip
import json
from analyze import HERE, save


def main():
    records = []
    for path in sorted((HERE.parent / "formal_energy/results").glob("*.json.gz")):
        data = json.loads(gzip.decompress(path.read_bytes()))
        arm = data.get("methods", {}).get("Proposed", {})
        events = [e for e in arm.get("events", []) if e["stage"] == "construct"]
        seeds = [data["certificates"][e["id"]] for e in events]
        records.append(dict(case=data["case"]["id"], plant=data["case"]["plant"],
                            jobs_hash=data["jobs_hash"], entry_safe=data["history"]["safe"],
                            seed_count=len(seeds), unsafe=sum(not c["safe"] for c in seeds),
                            hottest_seed_C=max((c["peak"] for c in seeds), default=None),
                            delivered=bool(arm.get("winner"))))
    save("archive_inventory.csv", records)


if __name__ == "__main__":
    main()

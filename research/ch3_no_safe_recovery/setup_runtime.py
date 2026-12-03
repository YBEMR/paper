"""Restore the published deadline runtime and verify formal entry bytes."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
DL = ROOT/"research/ch3_formal_deadline_evaluation"
FORMAL = "a38630d8b9e2a025e13992203e64b760b8e33870"
DEADLINE = "92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea"
DIAG = "9c273291ada2949b634c2cce441dbbad472f4483"
RAW = "https://raw.githubusercontent.com/YBEMR/paper/"


def read(path):
    return json.loads(path.read_bytes())


def sha(body):
    return hashlib.sha256(body).hexdigest()


def download(commit, path):
    for attempt in range(3):
        try:
            with urlopen(RAW+commit+"/"+quote(path), timeout=30) as reply:
                return reply.read()
        except OSError:
            if attempt == 2:
                raise


def main(runtime):
    layout = ROOT/"research/ch3_formal_energy_evaluation/config/runtime_layout.json"
    rows = read(layout)
    assert len(rows) == 200

    def restore(row):
        dest = runtime/row["area"]/row["destination"]
        if not dest.exists():
            body = download(row["commit"], row["path"])
            assert sha(body) == row["sha256"], row
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)
        assert sha(dest.read_bytes()) == row["sha256"], dest

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(restore, rows))
    entries = ("ch3_direct_thermal_final/cold_cell.py", "ch3_center_only/simplified.py",
               "ch3_mapping_first_nested/paired.py", "ch3_integrated_quality_v1/trial.py",
               "ch3_integrated_quality_v3/hot.py", "ch3_integrated_quality_v3/online.py",
               "m6a_global_frequency_mapping/experiment.py", "m6a_global_frequency_mapping/frequency.py",
               "m6a_global_frequency_mapping/dp.cpp")
    driver = runtime/"transfer/driver"
    for name in entries:
        official = download(FORMAL, "research/"+name)
        assert official == (driver/name).read_bytes(), name
    for name in ("deadline_adapter.py", "inputs/cases.json", "inputs/neutral.json"):
        assert (DL/name).read_bytes() == download(DEADLINE,
                                                 "research/ch3_formal_deadline_evaluation/"+name)
    dp = driver/"m6a_global_frequency_mapping"
    subprocess.run(["g++", "-O3", "-std=c++17", "-ffp-contract=off", "-fPIC",
                    "-shared", "dp.cpp", "-o", "dp.so"], cwd=dp, check=True)
    # This historical witness is accessible to the gate only.
    proof = download(DIAG, "research/ch3_fixed_mapping_recovery/results/evidence/D200-N10.tar.xz")
    (runtime/"gate-N10.tar.xz").write_bytes(proof)
    ready = dict(formal=FORMAL, deadline=DEADLINE, diagnostic=DIAG, runtime_layout_sha256=sha(layout.read_bytes()),
                 source_hashes={name: sha((driver/name).read_bytes()) for name in entries},
                 evidence_sha256=sha(proof), dp_sha256=sha((dp/"dp.so").read_bytes()),
                 compiler=subprocess.check_output(["g++", "--version"], text=True).splitlines()[0])
    (runtime/"setup.json").write_text(json.dumps(ready, indent=2)+"\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())

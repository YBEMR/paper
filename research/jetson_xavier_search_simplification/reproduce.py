from pathlib import Path
import gzip
import json
import hashlib
import os
import subprocess
import sys

here = Path(__file__).resolve().parent
raw = (here / "source_bundle.json.gz").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "04df5aed9d59dfd912f515c2c34332b5c7fb59ca752d499d38e8bdb13f680238"
target = Path(sys.argv[1] if len(sys.argv) > 1 else "xavier-reproduction").resolve()
target.mkdir(parents=True, exist_ok=False)
for name, content in json.loads(gzip.decompress(raw)).items():
    assert Path(name).name == name
    (target / name).write_bytes(content.encode("utf-8"))
env = os.environ.copy()
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
    env[key] = "1"
subprocess.run([sys.executable, "run.py"], cwd=target, env=env, check=True)

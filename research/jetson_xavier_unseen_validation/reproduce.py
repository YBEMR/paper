# Reproduce the recorded validation with the parent study's frozen inputs.
# Usage: python reproduce.py NEW_OUTPUT_DIRECTORY
from pathlib import Path
import gzip
import json
import hashlib
import shutil
import sys
import os
import subprocess

here = Path(__file__).resolve().parent
dest = Path(sys.argv[1]).resolve()
dest.mkdir(parents=True, exist_ok=False)
prior = json.loads(gzip.decompress((here.parent / "jetson_xavier_search_simplification" / "source_bundle.json.gz").read_bytes()))
for name in ("pilot_source.py", "source_parameters.json", "prior_preflight.json"):
    (dest / name).write_bytes(prior[name].encode("utf-8"))
raw = gzip.decompress((here / "run_validation.py.gz").read_bytes())
assert hashlib.sha256(raw).hexdigest() == "cd434a1a00228089092e36281befaa856bd7e53ebe2132700492a018ce84e98d"
(dest / "run_validation.py").write_bytes(raw)
shutil.copyfile(here / "registration.json", dest / "registration.json")
env = os.environ.copy()
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
    env[key] = "1"
subprocess.run([sys.executable, "run_validation.py"], cwd=dest, env=env, check=True)

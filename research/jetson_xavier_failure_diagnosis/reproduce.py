from pathlib import Path
import os, sys, hashlib, shutil, subprocess
here=Path(__file__).resolve().parent
dest=Path(sys.argv[1]).resolve();dest.mkdir(parents=True,exist_ok=False)
for l in (here/'INPUT_SHA256SUMS.txt').read_text().splitlines():
    digest,name=l.split(maxsplit=1);name=name.strip();assert hashlib.sha256((here/name).read_bytes()).hexdigest()==digest
    shutil.copyfile(here/name,dest/name)
for name in ('INPUT_SHA256SUMS.txt','registration.json','prior_failures.csv','verify_results.py','reproduce.py'):
    shutil.copyfile(here/name,dest/name)
env=os.environ.copy()
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS'):env[key]='1'
for mode in ('bounds','witness'):subprocess.run([sys.executable,'core.py',mode,'0','16'],cwd=dest,env=env,check=True)
subprocess.run([sys.executable,'verify_results.py'],cwd=dest,env=env,check=True)

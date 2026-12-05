from pathlib import Path
import gzip,json,base64,os,subprocess,sys
here=Path(__file__).resolve().parent
dest=Path(sys.argv[1]).resolve();dest.mkdir(parents=True,exist_ok=False)
for name,b64 in json.loads(gzip.decompress((here/'source_bundle.json.gz').read_bytes())).items():
    assert Path(name).name==name
    (dest/name).write_bytes(base64.b64decode(b64,validate=True))
env=os.environ.copy()
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS'):env[k]='1'
subprocess.run([sys.executable,'run.py'],cwd=dest,env=env,check=True)
subprocess.run([sys.executable,'summarize.py'],cwd=dest,env=env,check=True)

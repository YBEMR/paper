"""Copy only fixed Core research dependencies from the user's own Git checkout."""
import sys,subprocess,hashlib,pathlib
D=pathlib.Path(__file__).resolve().parent
REVISION='1e9231485906af8860b72158d0994e4cb42b14a8'
SUBDIR='research/x1_ch3_core_candidate_20261214/'
def source(rel):
    return subprocess.check_output(['git','-C',sys.argv[1],'show',REVISION+':'+SUBDIR+rel])
if len(sys.argv)!=2: raise SystemExit('python prepare.py /path/to/paper')
for l in (D/'upstream.sha256').read_text().splitlines():
    sha,rel=l.split('  ',1)
    b=source(rel)
    assert hashlib.sha256(b).hexdigest()==sha,rel
    path=D/rel
    if path.exists() and path.read_bytes()!=b:raise FileExistsError(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(b)
print("Core source and comparison tables verified.")

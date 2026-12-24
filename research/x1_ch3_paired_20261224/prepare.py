"""Restore a pinned experiment checkout, comparison sources, and dependency metadata."""
import subprocess as sp,sys,pathlib,json,os,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
work=R.parent
repo=Path(sys.argv[1]).resolve()
assert (repo/'.git').exists()
revision='918a0f0c99a3547c71da99d31889cee1aacfe87c'
registration='48c8dbe068d22b86a8e58e3fc36db0af2432ad11'
def git(*args):return sp.check_output(['git','-C',str(repo),*map(str,args)])
def emit(p,b):
    if p.exists() and p.read_bytes()!=b:raise FileExistsError(str(p))
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(b)
for d in ['logs','deps','results']:(work/d).mkdir(exist_ok=True)
for n,item in json.loads((R/'sources.json').read_bytes()).items():
    raw=git('show',item['ref']+':'+item['path'])
    assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==item['git_blob']
    emit(work/'deps'/n,raw)
for rel in ['FORMAL_ALGORITHMS.json','research/formal_algorithm_registry/check_ch3.py']:
    emit(work/'src'/rel,git('show',registration+':'+rel))
exact=work/'exact'
if not exact.exists():
    git('worktree','add','--detach','--no-checkout',exact,revision)
    sp.run(['git','-C',exact,'sparse-checkout','set','--cone','research/x1_ch3_simplified_candidate_20261217'],check=True)
    sp.run(['git','-C',exact,'checkout','--detach',revision],check=True)
x=exact/'research/x1_ch3_simplified_candidate_20261217'
sp.run([sys.executable,'-B',x/'pilot/prepare.py',repo],check=True)
identity=sp.check_output([sys.executable,'-B',work/'src/research/formal_algorithm_registry/check_ch3.py','--checkout',exact])
assert json.loads(identity)==json.loads((R/'identity.json').read_bytes())
print('static identities pass',x)

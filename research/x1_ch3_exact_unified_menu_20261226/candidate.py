"""Load only the original Unified local generator into Exact's pinned physical engine."""
import ast,os,hashlib,types
from pathlib import Path
import numpy as np
from numba import njit
import local,standalone as st
from fastkernel import scan4
def bind(path,pin,wanted):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==pin
    tree=ast.parse(path.read_text(),filename=str(path))
    tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in wanted]
    assert {n.name for n in tree.body}==set(wanted)
    exec(compile(tree,str(path),'exec'),globals())
x=st.x;cm=x.cm;px=x.px
bind(Path(os.environ['FRESH50'])/'support/quota/proposed.py',
     '2be56fb7cb1dead24d56c2c4a96dc647e2cf4450913234e91af59c4d4ed1968d',['single_class_counts'])
s=types.SimpleNamespace(single_class_counts=single_class_counts,scan4=scan4)
LEVELS=(8500,9000,9500,10000)
three=Path(os.environ['THREE_DIR'])/'three.py'
assert 'LEVELS=(8500,9000,9500,10000)'in three.read_text()
bind(three,'dc0457c62c3e5d185603b4773955f77c9c5ee02b2ba813aa527697fc855feff9',['build_menu'])
bind(Path(os.environ['SIX_U'])/'unified.py',
     '70a7ba8b900c42beba1b15134645cb32a2371781f61951efe10aaaf90ae691d7',['prefixes','generate'])
for mod in ['local.py','fastkernel.py']:
    assert (Path(local.__file__).parent/mod).read_bytes()==(Path(os.environ['FRESH50'])/'support/exact/localstudy/src'/mod).read_bytes()
old_menu=local.exact_menu
old_modes=local.modes
def enable(use):
    global explicit,log,menus
    explicit={};log=[];menus={}
    local.exact_menu=menu if use else old_menu
    local.modes=assignment if use else old_modes
def menu(n,dl,tail):
    z=generate(n,dl,tail,explicit,log)
    menus[n]=len(z)
    return z
def assignment(j,ix,q):
    # Negative phase IDs carry a stored per-request mapping, never a modular phase.
    if q in explicit:
        assert q[2+(len(q)-2)//3]<0 and len(explicit[q])==len(j)
        return explicit[q]
    assert q[2+(len(q)-2)//3]>=0
    return old_modes(j,ix,q)
def warm(c):
    n=tuple(c['counts'][0]);dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    enable(True)
    j,H,ix,entry=local.context(n,dl,tail)
    for q in menu(n,dl,tail):assignment(j,ix,q)
    prefixes(j,px.dur,entry)
    enable(False)

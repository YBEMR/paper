"""D283 input order, with a seeded permutation of the three implementations within a case."""
import os,sys
from pathlib import Path
sys.path.insert(0,os.environ['HU'])
from design import *
H=root
assert sha(H/'SHA256SUMS')=='9ad0d077990c5302d8a2ed84a47133f28a37fb187fe79391904942346cf0a17d'
root=Path(__file__).resolve().parent
out=Path(os.getenv('PLUS_TABLES',root/'tables'))
saved=Path(os.getenv('PLUS_RAW',root/'raw'))
plus={'Exact':'ExactPlus','Independent':'PIndependent','Reference':'PReference'}
role.update({v:k for k,v in plus.items()})
family={a:('ExactPlus' if a in plus.values()else 'Exact'if a==r else 'Hybrid')for a,r in role.items()}
def paired(t):
    sides=['Exact']
    if t in scenes:sides+=['Independent']
    if t in hset:sides+=['Reference']
    return sorted(sides+[names[a]for a in sides]+[plus[a]for a in sides],key=lambda a:rank([20261226285,t,a]))
def dispatch():
    return canon({t:paired(t)for t in queue})+'\n'
if __name__=='__main__':
    f=root/'order.json'
    if f.exists():assert f.read_text()==dispatch()
    else:f.write_text(dispatch())
    print(len(cases),collections.Counter(a for t in queue for a in paired(t)))

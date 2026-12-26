"""Exploratory third round. No initial electrothermal evaluation before retiming."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import follow as study2
from follow import *
parents={'Final':'Init','Bare':'Lean'}
source={'Mirror':'ExactPlus'}
for a,b in parents.items():
    source.update({a:b,'I_'+a:ind[b],'R_'+a:ref[b]})
C={**C,**{a:C[b]for a,b in source.items()}}
def paired(t):
    items=['Mirror',*parents]
    if t in scenes:items+=['I_'+a for a in parents]
    if t in hset:items+=['R_'+a for a in parents]
    return sorted(items,key=lambda a:rank([20261227001,t,a]))
def dispatch():
    return canon(dict(sources=source,order=rank([[t,paired(t)] for t in queue]),inputs=rank(cases)))+'\n'
if __name__=='__main__':
    f=root/'post.json'
    if f.exists():assert f.read_text()==dispatch()
    else:f.write_text(dispatch())
    assert sum(len(paired(t))for t in queue)==9700
    print(source)

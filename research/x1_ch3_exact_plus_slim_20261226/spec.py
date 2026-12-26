"""D285. Freeze the grid, including collapsing identically defined control arms before execution."""
import sys,os
from pathlib import Path
sys.path.insert(0,os.environ['PLUS_DIR'])
from study import *
X=root;root=Path(__file__).resolve().parent
assert sha(X/'SHA256SUMS')=='f6c45345114584fe687585ba5fc6076e6c6c7b3fca7a37463a245abbc4ad29cf'
out=Path(os.environ.get('SLIM_TABLES',root/'tables'))
saved=Path(os.environ.get('SLIM_RAW',root/'raw'))
from typing import NamedTuple
class Choice(NamedTuple):
    menu:str='Full'
    front:str='G'
    select:str='First'
    width:int=4
    dp:str='Exact'
    diverse:bool=True
    independent:bool=False
V={
 'ExactPlus':Choice(select='Table'),
 'Energy':Choice(select='J'),
 'Four':Choice(),
 'Two':Choice(width=2),
 'One':Choice(width=1),
 'Plain':Choice(diverse=False),
 'Local':Choice(front='R'),
 'Init':Choice(dp='Init'),
 'Short':Choice(front='R',dp='Init'),
 'Quota':Choice(menu='Quota'),
 'Prefix':Choice(menu='Prefix'),
 'Direct':Choice(menu='Prefix',front='R',dp='Init'),
 'NoDP':Choice(select='None',width=0,dp='Off'),
}
# Same independently selected single path. Keep the original nomination in Table/J for timing.
def independent(c):
    return c._replace(independent=True,diverse=False,width=int(c.width>0))
def reference(c):
    return c._replace(front='R' if c.front=='R' else 'G0',dp='Off' if c.dp=='Off' else 'Ref')
def aliases(func,prefix):
    chosen={}
    return {a:chosen.setdefault(func(c),prefix+a)for a,c in V.items()}
ind=aliases(independent,'I_');ref=aliases(reference,'R_')
C={**V,**{ind[a]:independent(c)for a,c in V.items()},**{ref[a]:reference(c)for a,c in V.items()}}
assert len(C)==len(set(C.values()))
def paired(t):
    z=list(V)
    if t in scenes:z+=list(dict.fromkeys(ind.values()))
    if t in hset:z+=list(dict.fromkeys(ref.values()))
    return sorted(z,key=lambda a:rank([20261226286,t,a]))
def dispatch():
    return canon(dict(versions={a:c._asdict() for a,c in C.items()},ind=ind,ref=ref,
          order=rank([[t,paired(t)]for t in queue]),sources=[rank(cases),rank(layout)]))+'\n'
if __name__=='__main__':
    f=root/'grid.json'
    if f.exists():assert f.read_text()==dispatch()
    else:f.write_text(dispatch())
    print(len(V),len(set(ind.values())),len(set(ref.values())),sum(len(paired(t))for t in queue))

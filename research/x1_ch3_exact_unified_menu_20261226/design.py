"""All five experiments and both validation panels exactly as used in D282."""
import sys,os
from pathlib import Path
sys.path.insert(0,os.environ['EF'])
import protocol as prior
from protocol import *
root=Path(__file__).resolve().parent
out=Path(os.environ.get('HU_TABLES',root/'tables'))
saved=Path(os.environ.get('HU_RAW',root/'raw'))
assert sha(P/'SHA256SUMS')=='94334efcd114d25b97bb686c0f7fdeb7e8ded3d3ceff207ef74e1efb3c2e0083'
assert manifest()==(P/'manifest.json').read_text()
focus=json.loads((P/'focus.json').read_bytes())
cases.update(focus)
assert len(set(map(key,cases.values())))==len(cases)==2300
names={'Exact':'Hybrid','Independent':'HIndependent','Reference':'HReference'}
role={**{v:k for k,v in names.items()},**{k:k for k in names}}
def paired(t):
    sides=['Exact']
    if t in scenes:sides+=['Independent']
    if t in hset:sides+=['Reference']
    return sorted(sides+[names[a]for a in sides],key=lambda a:rank([20261226284,t,a]))
queue=sorted(cases,key=lambda t:(t in focus,t in fresh,rank(['paired',t])))
def order():
    return canon({t:paired(t)for t in queue})+'\n'
if __name__=='__main__':
    file=root/'order.json'
    if file.exists():assert file.read_text()==order()
    else:file.write_text(order())
    print(len(cases),collections.Counter(a for t in queue for a in paired(t)))

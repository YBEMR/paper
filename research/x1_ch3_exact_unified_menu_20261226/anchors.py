"""Extract content hashes from D282. No output from this phase is fed to the solver."""
import sys,lzma
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design import *
def token(o):
    return rank(dict(row={k:v for k,v in o['row'].items()if k not in ('cpu','wall','stage_s')},
                     cert=o['cert'],receipt={k:v for k,v in o.get('receipt',{}).items()if k!='wall_s'}))
def index(f):
    with lzma.open(f) as file:
        for line in file:
            x=json.loads(line);t=x['tag'];assert x['key']==key(cases[t])
            data=x['data'];u=data['Unified']['row']
            yield t,dict(records={a:token(data[a])for a in names if a in data},
                 menu=u['menu'],prefix=u.get('prefix',[]),menu_hash=u.get('menu_hash'),jobs=u['jobs'])
if __name__=='__main__':
    db=dict(item for f in sorted((P/'raw').glob('*.xz'))for item in index(f))
    assert set(db)==set(cases)
    dst=S/'prior.json'
    dst.with_suffix('.part').write_text(canon(db))
    dst.with_suffix('.part').replace(dst)
    print(len(db),'inputs from D282')

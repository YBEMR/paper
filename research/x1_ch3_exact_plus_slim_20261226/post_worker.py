"""Keep first-pass workers, the original timing screen and final certification."""
import sys,os,inspect
from functools import lru_cache
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import post
sys.modules['spec']=post
@lru_cache(None)
def terminal():
    import variants
    original=variants.original
    src=inspect.getsource(original)
    i=src.index('        for _,*path in paths:')
    k=src.index('        elapsed=time.perf_counter()-start',i)
    src=src[:i]+'''        assert direct and len(selected)<=4
        construct_time=time.perf_counter()-construct_start-menu_time-candidate_time
        stats["seed_best"]=None
        picks=[]
        for choice in selected:
            if done():break
            p=choice["plan"]
            key=x.schedule_hash(p)
            picks.append(key)
            stages.append(dict(id=key,stage="construct",origin=choice["path"]))
            stats["attempts"]+=1
            tick=time.perf_counter()
            z=x.retime(j,p,H,entry,None,ini[None,:]*plant.beta)
            assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
            refine_time+=time.perf_counter()-tick
            stats.setdefault("joint_results",[]).append(submit(z,"joint",key))
        stats["seeds_for_joint"]=picks
''' + src[k:]
    ns=original.__globals__.copy()
    exec(compile(src,'<D285 post-retiming evaluation>','exec'),ns)
    return ns['solve_case']
def activate(a):
    import variants
    if a in post.source and a!='Mirror':
        assert variants.cfg.select=='First' and variants.cfg.dp in ('Ref','Init')
        variants.run=terminal()
    else:
        assert variants.run is variants.original
        terminal()
s=(post.root/'worker.py').read_text()
def swap(x,y):
    global s
    assert s.count(x)==1
    s=s.replace(x,y)
swap('grid.json','post.json')
swap('import candidate as block',"sys.path.insert(0,os.environ['HU'])\nimport candidate as block")
swap("vr.enable(C[a])","vr.enable(C[a]);activate(a)")
swap("set(seeds+after)","set(seeds+after if a=='Mirror' else after)")
swap("f'{core}-{k}'","f'post-{core}-{k}'")
swap("if capture['arm']=='ExactPlus':","if capture['arm'] in ('ExactPlus','Mirror'):")
exec(compile(s,'<D285 batch 3>','exec'))

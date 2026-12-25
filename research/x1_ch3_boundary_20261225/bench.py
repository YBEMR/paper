"""python -ISB bench.py N. Each invocation of solve starts from the input."""
import sys,inspect,json,lzma,multiprocessing as mp,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study_io import b,P,grid,groups,stable,order,ROUNDS
import run,method,joiner
from method import cm

def identity():
    source=inspect.getsource(joiner.solve)
    pre,addition=source.split('    # BEGIN boundary\n')
    _,post=addition.split('    # END boundary\n')
    assert pre+post.rstrip()==inspect.getsource(method.solve).rstrip()

def pack(value):
    return json.dumps(value,default=cm.serial,allow_nan=False,separators=(',',':'))

def work(t):
    results={};times=[]
    for i in range(ROUNDS):
        turn={}
        for name in order(t,i):
            solver=method if name=='Guard' else joiner
            r,p,z=solver.solve(grid[t],'Guard')
            turn[name]=dict(cpu=r['cpu'],wall=r['wall'],extra_ns=r.get('extra_ns',0))
            if i==0:
                results[name]=(r,p,z)
            else:
                a,b1,c1=results[name]
                assert pack((stable(r),p,z))==pack((stable(a),b1,c1)),(t,i,name)
        times.append(turn)
    g,pg,cg=results['Guard']
    a,pa,ca=results['Bridge']
    if g['status']!='timing':
        assert pack((stable(g),pg,cg))==pack((stable(a),pa,ca))
    else:
        assert not (pg or cg or g['initial']) and a['join'] and len(a['after'])<=1
    return pack(dict(tag=t,group='join',limit=grid[t]['limit_C'],arms={'Guard':g,'Bridge':a},
                     plans=pa,cert=ca,times=times)).encode()

def execute(n):
    identity()
    run.warm(2)
    (P/'raw').mkdir(exist_ok=True)
    start=time.monotonic()
    with mp.get_context('fork').Pool(n) as pool:
        for dest,_,tags in groups():
            tmp=dest.with_suffix('.tmp')
            assert not (dest.exists() or tmp.exists())
            with lzma.open(tmp,'wb',preset=4) as stream:
                for row in pool.imap(work,tags,chunksize=3):
                    stream.write(row+b'\n')
            tmp.replace(dest)
            print(dest.name,dest.stat().st_size,round(time.monotonic()-start,1),flush=True)

if __name__=='__main__':
    execute(int(sys.argv[1]))

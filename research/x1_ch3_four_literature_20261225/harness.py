"""Pinned X1 calibration, explicit clocks and attempt-level accounting."""
import os,sys,time,hashlib,collections,shutil,tempfile
from pathlib import Path
import inputs as v
sys.path.insert(0,os.environ['X1_LIBS'])
os.environ['X']=str(v.d.S/'support/exact')
# The old driver creates directories at import time. Keep them outside the repository.
v.W.mkdir(exist_ok=True,parents=True)
scratch=tempfile.TemporaryDirectory(dir=v.W)
base=Path(scratch.name)
for rel in ['study/competitors.py','study/zl.py','study/cases.json','deps/independent.py','deps/protocol.json']:
    dest=base/rel
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(v.F/rel,dest)
sys.path.insert(0,str(base/'study'))
import competitors as m
from competitors import ind,cm,rv,np,px
import scipy,numba,llvmlite
assert (np.__version__,scipy.__version__,numba.__version__,llvmlite.__version__)==('1.26.4','1.13.1','0.61.2','0.44.0')

def setup(k):
    m.init(k)
    global dimension
    dimension=k
    assert cm.limit==80 and len(px.dur)==k
    assert m.settings['cauws']==[[4,0.0],[8,0.0],[4,4.0],[8,4.0]]

def cert(c,p,j,H,cl,ini):
    cm.validate(j,p,H,cl)
    L=cm.ledger(j,p,H,cl)
    z,_=cm.evaluate(c['plant'],L,ini)
    return dict(z,ref=L[2],sw=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())

def solve(t,name,generate,trial=0):
    c=v.cases[t]
    assert len(c['counts'][0])==dimension
    tic=time.process_time()
    w=time.perf_counter()
    pl,cl,ini,j,H=m.prepare(c)
    proof=m.witness(c,px.dur) or m.explain(j,px.dur)
    bad='scene' in proof or proof.get('status')=='proven_infeasible'
    z=dict(arm=name,tag=t,trial=trial,jobs=rv.digest(j),inlet=float(35+max(ini[px.obs])),
           proof=proof if bad else None,attempts=[],plans={},cert={},winner=None)
    if not bad:
        for plan,info in generate(t,c,j,H,cl,pl,ini,trial):
            if plan is not None:
                key=rv.digest(plan)
                if key not in z['plans']:
                    try:value=cert(c,plan,j,H,cl,ini)
                    except AssertionError:
                        if name!='CAuWS':raise
                        try:cm.validate(j,plan,H,cl)
                        except AssertionError:pass
                        else:raise
                        info.update(why='invalid_plan',rejected=plan)
                        z['attempts'].append(info)
                        continue
                    z['plans'][key]=plan
                    z['cert'][key]=value
                info['id']=key
            z['attempts'].append(info)
        good=[h for h,a in z['cert'].items() if a['safe']]
        z['winner']=min(good,key=lambda h:(z['cert'][h]['J'],h),default=None)
    z['status']='proof' if bad else 'ok' if z['winner'] else 'thermal' if z['cert'] else 'none'
    z.update(cpu=time.process_time()-tic,wall=time.perf_counter()-w)
    v.save(name,t,z,cm.serial,trial)
    return z['status'],z['cpu']

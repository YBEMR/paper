"""Run frozen X1 comparator modules. Supply a new input catalogue, isolated scratch and atomic output."""
import sys,os,types,json,gzip,hashlib,collections,time,fcntl
from pathlib import Path
k,core=map(int,sys.argv[1:3])
os.sched_setaffinity(0,{core})
root=Path(__file__).resolve().parent
R=Path(os.environ['LEAN_ROOT'])/'research'
S=R/'x1_ch3_fresh50_20261225'
L=R/'x1_ch3_four_literature_20261225'
Y=R/'x1_ch3_yao_fair_20261225'
X=Path(os.environ['EXACT_ROOT'])/'research/x1_ch3_simplified_candidate_20261217'
D=R/'x1_ch3_exact_plus_slim_20261226'
W=Path(os.environ['OUT'])
src=(Path(os.environ['HOLD'])/'manifest.json').read_bytes()
assert hashlib.sha256(src).hexdigest()=='250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8'
manifest=json.loads(src);cases=manifest['cases']
assert len(cases)==1850
for line in (L/'adapters.sha256').read_text().splitlines():
    h,p=line.split()
    assert hashlib.sha256((S/p).read_bytes()).hexdigest()==h
assert os.environ['OPENBLAS_CORETYPE']=='Haswell'
sys.path[:0]=[str(Y),str(L),os.environ['X1_LIBS']]
# Redirect the historic catalogue and work area, retaining all measured solver functions.
v=types.ModuleType('inputs')
v.F=S/'fresh50';v.W=W;v.d=types.SimpleNamespace(S=X.parent)
v.cases=json.loads((L/'cases.json').read_bytes())
sys.modules['inputs']=v
def target(a,t):return W/'lit'/(a+'_'+t+'.gz')
def save(a,t,z,serial,trial):
    assert trial==0
    # The platform stores temperatures relative to 35 C for every ambient.
    z.update(core=core,ambient=cases[t]['ambient_C'],inlet_C=z['inlet'])
    f=target(a,t);assert not f.exists()
    temp=f.with_suffix('.tmp')
    temp.write_bytes(gzip.compress(json.dumps(z,default=serial,allow_nan=False,separators=(',',':')).encode(),compresslevel=1,mtime=0))
    temp.replace(f)
v.save=save
design=types.ModuleType('design450')
design.v=v;design.L=L
design.key=lambda t,r:int.from_bytes(hashlib.sha256(f'X1-Yao-251225:{t}:{r}'.encode()).digest()[:4],'big')
sys.modules['design450']=design
# harness.py sets X from the original imported layout. Point only that lookup to the pinned Exact root.
class Support:
    def __truediv__(self,p):
        assert p=='support/exact'
        return X
v.d.S=Support()
import cauws as ca, factorial as ga,zl_run as zl
assert ca.solve is zl.solve is ga.solve and ca.ind.fit_block is ca.m.orig_fit
ga.prepare(k);zl.compare(k)
ca.stats=collections.Counter()
ca.ind.fit_block(ca.np.array([[0,0,350,0,3]]),ca.px.dur,ca.px.inc,ca.np.array([0,0]),
                ca.np.array([6,11]),(),None,time.perf_counter()+5)
m=ca.m;np=ca.np
thermal=manifest['thermal']
same={(r['rate'],r['pair']):r['tag']for r in thermal if r['ambient']==35}
rngkey={r['tag']:same[r['rate'],r['pair']]for r in thermal}
if k==2:
    s=(D/'warm_lit.py').read_text()
    exec(s[s.index('def prepare(c):'):s.index('for t in sorted(main&hset):')])
    for t in sorted(same.values()):
        x=m.prepare(cases[t]);y=prepare(cases[t])
        assert x[0]is y[0] and not np.any(x[0].ambient) and all(np.array_equal(a,b)for a,b in zip(x[1:],y[1:]))
    for temp in (25,30,35,40):m.rv.initial('P0-S-E0',temp,2600,'history_pair')
    m.prepare=prepare
v.cases.update(cases)
def ge(t,*args):yield from ga.variant('GE')(rngkey.get(t,t),*args)
arms=['Zhou','Li','CAuWS','GE']
def rank(t):return hashlib.sha256(('holdout-six/'+t).encode()).hexdigest()
tags=sorted((t for t,c in cases.items()if len(c['counts'][0])==k),key=rank)
print('ready',k,core,flush=True)
parts=int(os.environ.get('PARTS',1));part=int(os.environ.get('PART',0))
assert 0<=part<parts
for t in tags[part::parts]:
    if all(target(a,t).exists()for a in arms):continue
    with (W/'lock'/t).open('a+')as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:continue
        for a in sorted(arms,key=lambda a:rank(a+t)):
            if target(a,t).exists():continue
            if a in ('Zhou','Li'):zl.arm=a;gen=zl.generate
            elif a=='CAuWS':gen=ca.generate
            else:gen=ge
            print('start',t,a,flush=True)
            status,cpu=ga.solve(t,a,gen,0)
            print('done',t,a,status,round(cpu,4),flush=True)
print('PASS',k,core,flush=True)

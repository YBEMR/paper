"""Supply the X1 ambient boundary and initial history to the four existing adaptations."""
import sys,os,time,fcntl,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec import cases,hset,main,rank,thermal,S,Z,read,root
sys.path[:0]=[os.environ['SIX'],os.environ['CORE250']]
from core import v
import cauws as ca
import factorial as ga
import zl_run as zl
cpu=int(sys.argv[1])
os.sched_setaffinity(0,{cpu})
assert ca.solve is zl.solve is ga.solve and ca.ind.fit_block is ca.m.orig_fit
ga.prepare(2);zl.compare(2)
ca.stats=collections.Counter()
ca.ind.fit_block(ca.np.array([[0,0,350,0,3]]),ca.px.dur,ca.px.inc,ca.np.array([0,0]),
                ca.np.array([6,11]),(),None,time.perf_counter()+5)
m=ca.m
np=ca.np
original=m.prepare
arms=['Zhou','Li','CAuWS','GE']
same={(r['rate'],r['pair']):r['tag']for r in thermal if r['ambient']==35}
rngkey={r['tag']:same[r['rate'],r['pair']]for r in thermal}
# Force an active-temperature check on all 150 original 35 C calendars before enabling.
def prepare(c):
    assert c['limit_C']==80 and c['plant']=='P0-S-E0'and len(c['counts'][0])==2
    temp=c['ambient_C']
    cl,ini=m.rv.initial(c['plant'],temp,c['history_period'],c['entry_clock'])
    jobs,H=m.rv.calendar(c)
    m.plant.ambient=m.plant.K@np.full(8,temp-35.)
    m.plant.cache.clear()
    assert m.cm.matrices.__self__ is m.plant and ca.px.matrices.__self__ is m.plant
    return m.plant,np.array(cl),ini,jobs,H
for t in sorted(main&hset):
    x=original(cases[t]);y=prepare(cases[t])
    assert x[0]is y[0] and not np.any(x[0].ambient) and all(np.array_equal(a,b)for a,b in zip(x[1:],y[1:]))
for temp in [25,30,35,40]:
    m.rv.initial('P0-S-E0',temp,2600,'history_pair')
v.cases.update(cases)
m.prepare=prepare
def ge(t,*args):
    # Reuse the 35 C tag for Yao's PRNG only. The calendar, inlet and plant are those of t.
    yield from ga.variant('GE')(rngkey[t],*args)
def run(t):
    for a in sorted(arms,key=lambda a:rank([20261226290,t,a])):
        if v.path(a,t).exists():continue
        if a in ('Zhou','Li'):zl.arm=a;gen=zl.generate
        elif a=='CAuWS':gen=ca.generate
        else:gen=ge
        print('start',t,a,flush=True)
        status,cputime=ga.solve(t,a,gen,0)
        print('done',t,a,status,round(cputime,3),flush=True)
if len(sys.argv)>2:
    for t in sys.argv[2:]:
        assert t in hset
        run(t)
        if t in main:
            old={r['arm']:r for r in read(Z/'tables/calls.csv')if r['tag']==t}
            for a in arms:
                o=v.load(a,t);r=old['Yao-GE' if a=='GE' else a]
                assert o['status']==r['status'],(t,a,o['status'],r['status'])
                if o['winner']:assert abs(float(r['J'])-o['cert'][o['winner']]['J'])<1e-6,(t,a)
            print('CONTROL PASS',t,flush=True)
else:
    todo=sorted(hset-main,key=lambda t:rank([20261226291,t]))
    assert len(todo)==450
    for t in todo:
        if all(v.path(a,t).exists()for a in arms):continue
        with (S/'locks'/('lit-'+t)).open('a+')as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            run(t)
print('PASS',cpu,flush=True)

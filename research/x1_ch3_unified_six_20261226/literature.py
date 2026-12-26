"""CPU-pinned unmodified four X1 comparators. Exclusive per-tag lock, atomic results."""
import os,sys,time,hashlib,collections,fcntl
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path[:0]=[str(P),os.environ['CORE250']]
from design import cases,main,src,S
from core import v
import cauws as ca
import factorial as ga
import zl_run as zl
k,cpu=map(int,sys.argv[1:])
os.sched_setaffinity(0,{cpu})
assert ca.solve is zl.solve is ga.solve and ca.ind.fit_block is ca.m.orig_fit
tags=sorted((t for t in main-set(src) if len(cases[t]['counts'][0])==k),
 key=lambda t:(-len(cases[t]['counts']),hashlib.sha256(('six-order/'+t).encode()).hexdigest()))
arms=['Zhou','Li','CAuWS','GE']
if all(v.path(a,t).exists()for t in tags for a in arms):sys.exit(0)
ga.prepare(k);zl.compare(k)
ca.stats=collections.Counter()
ca.ind.fit_block(ca.np.array([[0,0,350,0,3]]),ca.px.dur,ca.px.inc,ca.np.array([0,0]),
                ca.np.array([6,11]),(),None,time.perf_counter()+5)
v.cases.update(cases)
for i,t in enumerate(tags):
 with (S/'locks'/('lit-'+t)).open('a+') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:continue
  for a in arms[i%4:]+arms[:i%4]:
   if v.path(a,t).exists():continue
   print('start',t,a,time.time(),flush=True)
   if a in ('Zhou','Li'):zl.arm=a;gen=zl.generate
   elif a=='CAuWS':gen=ca.generate
   else:gen=ga.variant('GE')
   print('done',t,a,*ga.solve(t,a,gen,0),time.time(),flush=True)
print('pass',k,cpu)

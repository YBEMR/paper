import os,sys,hashlib,random,json,gzip,fcntl
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from config_six import cases,main,src,layout,S,seq,heat,arms
k,cpu=map(int,sys.argv[1:]);os.sched_setaffinity(0,{cpu})
from modes import warm,solve,cm
warm(k)
rank=lambda t:hashlib.sha256(('six/7932b60/'+t).encode()).hexdigest()
tags=sorted([t for t in cases if len(cases[t]['counts'][0])==k],key=lambda t:(0 if t in heat else 1 if t in seq else 2,rank(t)))
for i,t in enumerate(tags):
 with (S/'locks'/('uni-'+t)).open('a+') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:continue
  order=sorted(arms(t),key=lambda a:rank(t+'/'+a))
  for a in order:
   f=S/'uni'/f'{a}_{t}.gz'
   if f.exists():continue
   rec=solve(cases[t],a)
   d=dict(tag=t,arm=a,core=cpu,**rec)
   tmp=f.with_suffix('.part')
   tmp.write_bytes(gzip.compress(json.dumps(d,default=cm.serial,separators=(',',':'),allow_nan=False).encode(),compresslevel=1,mtime=0))
   tmp.replace(f)
   v=rec['row'];print(t,a,v['status'],v['checks'],round(v['cpu'],4),flush=True)
print('pass',k,cpu)

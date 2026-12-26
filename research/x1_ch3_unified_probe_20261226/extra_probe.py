import os,sys,itertools,gzip,fcntl,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs_probe import *
extra={}
for count,rate,amb,i in itertools.product([2,8],[128,144],[35,40],range(1,51)):
 key='a%d-%d-%d_%02d'%(count,rate,amb,i)
 c=(wide[f'w{rate}_{i:02d}']if count==2 else cross[('n8'if rate==128 else 'dense')+f'_{i:02d}'])
 extra[key]=dict(c,id=key,ambient_C=amb)
for i in range(1,51):
 k=f'expanded_{i:02d}';extra[k]=tp[f'T_ambient_40_{i:02d}']
def screen_all(M,ms,md,j,H,cl,row):
 import modes
 cm=modes.cm;np=modes.np
 seeds=[]
 for choices in itertools.product(*ms):
  u=np.concatenate([x[v]for x,v in zip(md,choices)])
  p,ok=cm.replay(j,u,H,cl);row['checks']+=1
  if ok:seeds.append(p)
 row['allpairs']=row['checks']
 return seeds

def main():
 cpu=int(sys.argv[1]);os.sched_setaffinity(0,{cpu})
 import worker_probe as w
 a=w.md
 whole=a.source(w.u.solve,[("row['checks']<=LIMIT and len(row['after'])<=PATHS","len(row['after'])<=row['checks']"),
      ("assert len({cert[k]['mapping'] for k in row['initial']})==len(row['initial'])","assert row['allpairs']==len(ms[0])*len(ms[1])")],
      {'screen':screen_all})
 a.solvers['Expanded']=whole
 a.warm(2)
 for tag in sorted(extra,key=lambda t:(0 if t.startswith('expanded')else 1,w.key(t))):
  dest=S/'obs'/(tag+'.gz')
  if dest.is_file():continue
  with (S/'locks'/tag).open('a+')as fd:
   try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:continue
   if dest.exists():continue
   arms=['Expanded']if tag.startswith('expanded')else ['Reference','RankOnly','DPOnly','Unified']
   rs={arm:a.solve(extra[tag],arm)for arm in sorted(arms,key=lambda arm:w.key(tag+arm))}
   for r in rs.values():assert r['row']['status']!='invalid_history'
   v=dict(tag=tag,results=rs,core=cpu)
   raw=json.dumps(v,separators=(',',':'),default=a.cm.serial,allow_nan=False).encode()
   tmp=dest.with_suffix('.part');tmp.write_bytes(gzip.compress(raw,compresslevel=1,mtime=0));tmp.replace(dest)
   print(tag,*[(m,x['row']['status'],x['row']['checks'])for m,x in rs.items()],flush=True)
if __name__=='__main__':main()

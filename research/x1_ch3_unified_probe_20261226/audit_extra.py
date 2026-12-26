"""Follow-up audit of complete local menu pairs and longer, warmer traces."""
from pathlib import Path
import sys,os,itertools,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
from extra_probe import extra
from audit_probe import cases,RAW,pack,T,batch,write,read
def parts():
 for g,v in itertools.groupby(sorted(extra),key=lambda t:t.rsplit('_',1)[0]):
  tags=list(v)
  for i in range(0,len(tags),10):yield g+'_%02d'%(i//10),tags[i:i+10]
def main():
 cases.update(extra)
 with mp.get_context('fork').Pool(min(9,len(os.sched_getaffinity(0))))as pool:
  if '--pack'in sys.argv:print('packed',len(pool.map(pack,list(parts()),chunksize=1)),flush=True)
  a=[];b=[]
  for i,(r,e,_,__)in enumerate(pool.imap_unordered(batch,[RAW/(name+'.jsonl.xz')for name,x in parts()]),1):
   a+=r;b+=e
   if i%10==0:print(i,len(b),flush=True)
 assert len(a)==1650 and {x['tag']for x in b}==set(extra) and len(b)==450
 write(T/'extra_calls.csv',sorted(a,key=lambda r:(r['tag'],r['arm'])))
 write(T/'extra_checks.csv',sorted(b,key=lambda r:r['tag']))
 print('PASS',len(b),len(a),sum(r['plans']for r in b),max(r['error']for r in b),sum(r['orig_matches']for r in b))
if __name__=='__main__':main()

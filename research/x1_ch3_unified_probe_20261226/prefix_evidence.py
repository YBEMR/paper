"""Post hoc inspection of the failed Unified runs only. Reproduce their beam and first late job."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs_probe import *
from worker_probe import md,u,np,cm
import collections,statistics
T=Path(os.environ.get('P_TABLES',P/'tables'))
out=[];cuts=[];isolated=[]
def record(M,ms,paths,j,H,cl,row):
 beam=M.beam('R8',384)
 assert len(beam)==384
 first=None;indices=collections.Counter()
 for k,(_,p,*_)in enumerate(beam):
  states=np.concatenate([d[m[i]]for d,m,i in zip(paths,ms,p)])
  if k==0:first=states
  retry=int(k==383)
  if retry:
   p=beam[0][1]
   states=np.where(first<8,7,11);assert np.any(first!=states)
  plan,ok=cm.replay(j,states,H,cl);assert not ok
  i=int(np.flatnonzero(plan[:,2]==0)[0]);t=int(j[i,0]);s=t//10000
  assert 0<=s<len(ms)
  indices[p[:s+1],retry]+=1
  if indices[p[:s+1],retry]==1:
   # Diagnostic only. Retain the last clocks, jobs, ready times, deadlines
   # and modes. Forget accelerator and postprocessor occupancy at this boundary.
   start=10000*s
   lo,hi=np.searchsorted(j[:,0],[start,start+10000])
   seg=j[lo:hi].copy()
   seg[:,[0,2,3,4]]-=start
   clocks=cl.copy()
   ends=[]
   for device in (0,1):
    prev=np.flatnonzero((states[:lo]>=8)==device)
    if len(prev):
     a=prev[-1];clocks[device]=states[a];ends.append(int(plan[a,2])-start)
    else:ends.append(-start)
   base=cm.replay(seg,states[lo:hi],H-start,clocks)[1]
   isolated.append(dict(tag=tag,attempt=k+1,stage=s+1,retry=retry,gpu_ms=ends[0]/10,dla_ms=ends[1]/10,
       post_end_ms=(max(ends)+2)/10 if lo else '',pass_if_idle=int(base)))
  cuts.append(dict(tag=tag,k=k+1,retry=retry,failed_stage=s+1,request=i+1,relative_ms=(t%10000)/10,job_type=int(j[i,1])))
  row['checks']+=1
 block=cuts[-384:];regions=[b['failed_stage']for b in block]
 out.append(dict(tag=tag,n=len(ms),checks=len(block),before_end=sum(s<len(ms)for s in regions),
   first_half=sum(2*s<=len(ms)for s in regions),unique_bad_prefixes=len(indices),max_repeated=max(indices.values()),
   distinct_first_fail=','.join(str(k)for k in sorted(set(regions))),median_ms=statistics.median(x['relative_ms']for x in block)))
 return []
md.warm(2)
test=md.with_globals(u.solve,screen=record)
for v in read(T/'failure.csv'):
 if v['unified']=='ok':continue
 tag=v['tag'];c=cross[tag]
 result=test(c)[0]
 assert result['status']==v['unified']=='timing'and result['checks']==int(v['full'])==384
write(T/'bad_prefix.csv',out)
import lzma
with lzma.open(T/'first_late.csv.xz','wt',preset=2)as f:
 w=csv.DictWriter(f,fieldnames=list(cuts[0]),lineterminator='\n');w.writeheader();w.writerows(cuts)
for name,ls in [('all',out),('stress',[r for r in out if not r['tag'].startswith('n')]),('dense',[r for r in out if r['tag'].startswith('dense')])]:
 print(name,len(ls),*[sum(r[z]for r in ls)for z in ('checks','before_end','first_half','unique_bad_prefixes')])

assert sum(v['unique_bad_prefixes']for v in out)==len(isolated)
write(T/'isolated.csv',isolated)
for name,ls in [('original',[x for x in isolated if x['tag'].startswith('n')]),('stress',[x for x in isolated if not x['tag'].startswith('n')])]:
 print('isolated',name,len(ls),sum(x['pass_if_idle']for x in ls),sum(max(x['gpu_ms'],x['dla_ms'])>0 for x in ls))

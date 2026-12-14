"""Diagnostic only. Compare the first 384 ranked configurations for the long coupled branch."""
from pathlib import Path
import os,sys,types
for name_ in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS'):os.environ[name_]='1'
root=Path(__file__).resolve().parent
counts_out=Path(sys.argv[2]) if len(sys.argv)>2 else None
sys.argv=[str(root/'recheck.py'),sys.argv[1],'long']
exec(compile((root/'recheck.py').read_text(encoding='utf8').split('\ntry:\n if name==')[0],sys.argv[0],'exec'),globals())
try:
 include('dp');include('combo');include('queues');include('lists')
 layers=[]
 assert tuple(x.CAP)==tuple(json.loads(read('final_algorithm/frozen_profile.json'))['capacities_ticks'])
 for t in ('heavy_3','heavy_4','heavy_8'):
  reset_menu()
  r,args=getrank(t)
  pushes=collections.Counter()
  def counted_push(queue,item):
   pushes[len(item[1])]+=1
   return heapq.heappush(queue,item)
  # Only instrument the original iterator. It starts with the root already in the heap.
  monitored=types.SimpleNamespace(heappush=counted_push,heappop=heapq.heappop)
  with patch.object(multirank,'heapq',monitored):
   a=list(itertools.islice(iter(r),K))
  with combo('Integer'):
   reset_menu()
   b,args2=getrank(t)
   assert args[0]==args2[0] and len(args[0])==int(fr[t]['scenes'])
   f=list(itertools.islice(forward_iter(b,math.inf),K))
   observed=[]
   s=list(thermal_by_layer(b,math.inf,observed))
   assert len(observed)==len(r.blocks)
   if t=='heavy_8':
    for depth,((_,ids),(generated,kept)) in enumerate(zip(r.blocks,observed),1):
     layers.append(dict(tag=t,stage=depth,choices=len(ids),best_first_pushes=pushes[depth],
                        beam_generated=generated,beam_retained=kept))
   assert f==a and len(s)==len(a)
   msg('ORDER',json.dumps(dict(tag=t,products=r.size,keep=len(a),forward_exact=a==f,
       kept_in_list=len(set(s)&set(a)),same_position=sum(v==w for v,w in zip(a,s)),
       first_difference=next((n+1 for n,(v,w) in enumerate(zip(a,s)) if v!=w),None))))
 if counts_out is not None:
  with counts_out.open('x',encoding='utf-8',newline='') as h:
   w=csv.DictWriter(h,fieldnames=list(layers[0]),lineterminator='\n')
   w.writeheader()
   w.writerows(layers)
 else:
  with (root/'search_counts.csv').open(encoding='utf-8-sig',newline='') as h:
   assert list(csv.DictReader(h))==[{k:str(v) for k,v in row.items()} for row in layers]
finally:
 tmpobj.cleanup()

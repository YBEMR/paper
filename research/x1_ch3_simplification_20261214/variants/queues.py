import heapq,itertools
import multirank
from multirank import RankedPaths
from mapping_diversity import policy
def getrank(t,counts=None):
 c=case(t)
 if counts is not None:c=dict(c,counts=counts)
 plant,entry,ini,h,j,H=formal.setup(c)
 counts=list(map(tuple,c['counts']))
 width=c['scene_s']*10000
 sections=np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(counts))))
 coords=[x.release_index(z) for z in sections]
 ms=[formal.menu(n,c['deadline_ms']*10,c['tail_ms']*10,True,c["plant"].split("-")[-1],deadline_bounds=True) for n in counts]
 modes=[{q:x.assignment(js,ix,q) for q in choices} for choices,js,ix in zip(ms,sections,coords)]
 for i,choices in enumerate(ms):
  distinct={}
  for q in choices:
   key=q[:2+len(counts[i])],modes[i][q].tobytes()
   distinct.setdefault(key,q)
  ms[i]=tuple(distinct.values())
 return RankedPaths(ms,plant,ini,c['scene_s'],'Proposed'),(ms,modes,j,H,entry,x.cm.replay)

from mapspace import search as maps
import textwrap
old_products=maps.products
old_iter=RankedPaths.iter_until
def brute_iter(r,deadline):
 assert not r.thermal_cap and r.size<300000
 a=[]
 for p in itertools.product(*(range(len(idx)) for _,idx in r.blocks)):
  s=r.initial
  for k,(mat,idx) in zip(p,r.blocks):s=mat[k]@s
  a.append((round(float(s[9]),10),*p))
 yield from sorted(a)
def batch_iter(r,deadline):
 # Score every path in a bounded working set, then sort the best candidates.
 assert not r.thermal_cap
 cap=384
 counts=tuple(len(idx) for _,idx in r.blocks)
 a=math.prod(counts)
 depth=len(counts)
 cut=depth-1
 while cut>0 and math.prod(counts[cut-1:])<=400000:cut-=1
 assert all(indices==list(range(n)) for (_,indices),n in zip(r.blocks,counts))
 best=[];visited=0
 for pref in itertools.product(*(range(n) for n in counts[:cut])):
  z=r.initial
  for k,(m,idx) in zip(pref,r.blocks):z=m[k]@z
  z=z.reshape((1,10))
  for m,idx in r.blocks[cut:-1]:
   z=(z@m.reshape((-1,10)).T).reshape((-1,10))
  v=(z@r.blocks[-1][0][:,9,:].T).ravel()
  visited+=len(v)
  top=best[cap-1][0]+1e-8 if len(best)>=cap else math.inf
  if np.min(v)>top:continue
  if len(v)>cap and (not np.isfinite(top) or np.count_nonzero(v<=top)>cap):
   top=min(top,np.partition(v,cap-1)[cap-1]+1e-8)
  cand=np.flatnonzero(v<=top)
  # Resolve pairs near ties in the original evaluation order.
  for p in zip(*np.unravel_index(cand,counts[cut:])):
   path=(*pref,*map(int,p));s=r.initial
   for k,(m,idx) in zip(path,r.blocks):s=m[k]@s
   best.append((round(float(s[9]),10),*path))
  best=sorted(best)[:cap]
 assert visited==a
 yield from best
def fullproducts(g,w):
 def cost(p):return sum(m*group[k][0] for m,group,k in zip(w,g,p))
 assert math.prod(map(len,g))<300000
 return iter(sorted(itertools.product(*(range(len(x)) for x in g)),key=lambda p:(cost(p),p)))
def noheap(m):
 if m=='Base':return contextlib.nullcontext()
 ctx=ExitStack()
 ctx.enter_context(patch.object(maps,'products',fullproducts))
 # the exact enumerator has no need to initialize lower bounds
 txt=textwrap.dedent(inspect.getsource(RankedPaths.__init__))
 scope=dict(multirank.__dict__)
 exec(txt[:txt.index('    # Shift each stage')],scope)
 ctx.enter_context(patch.object(RankedPaths,'__init__',scope['__init__']))
 ctx.enter_context(patch.object(RankedPaths,'iter_until',batch_iter if m=='BatchAll' else brute_iter))
 return ctx
def test_order(t):
 r,args=getrank(t); methods=['Heap','BatchAll']+(['FullSort'] if r.size<300000 else [])
 records=collections.defaultdict(list)
 ref=list(itertools.islice(iter(r),384))
 for rep in range(3):
  for m in methods[rep%len(methods):]+methods[:rep%len(methods)]:
   tic=pc();it={'Heap':old_iter,'FullSort':brute_iter,'BatchAll':batch_iter}[m](r,math.inf)
   a=list(itertools.islice(it,384));records[m].append(pc()-tic)
   assert a==ref,(t,m,next(((l,k) for l,k in zip(a,ref) if l!=k),None))
 msg('ORDER',json.dumps(dict(tag=t,count=r.size,recipe_counts=list(map(len,args[0])),same_top=len(ref),t=records)))
def test_mapping(t):
 allg=[]
 def wrap(g,w):
  allg.append((g,w))
  return old_products(g,w)
 with patch.object(maps,'products',wrap):
  r=run_case(t);checkref(r)
 for g,w in allg:
  n=math.prod(map(len,g));tr=collections.defaultdict(list)
  k=min(n,384)
  a0=list(itertools.islice(old_products(g,w),k))
  for i in range(3):
   for work,fn in [('Heap',old_products),('FullSort',fullproducts)]:
    if n>=300000 and work=='FullSort':continue
    tic=pc();p=list(itertools.islice(fn(g,w),k));tr[work].append(pc()-tic)
    assert p==a0
  msg('MAP',json.dumps(dict(tag=t,counts=list(map(len,g)),count=n,weights=w,compared=k if n<300000 else 0,t=tr)))

"""Selected simplifications. No edits to the reference implementation."""
import textwrap,heapq,multirank,limits,quota
from multirank import RankedPaths
include('thermal')
counts_used=collections.Counter()
def build_short_init():
 # Delete the backward-bound tables entirely.
 s=textwrap.dedent(inspect.getsource(RankedPaths.__init__))
 scope=dict(multirank.__dict__)
 exec(s[:s.index('    # Shift each stage')],scope)
 return scope['__init__']
short_init=build_short_init()
def forward_iter(self,deadline):
 counts_used['ordered_runs']+=1
 if not self.size:return
 heap=[(0.,(),self.initial)]
 end=len(self.blocks)
 while heap and pc()<deadline:
  score,path,z=heapq.heappop(heap)
  depth=len(path)
  if depth==end:
   yield (score,*path)
   continue
  mat,idx=self.blocks[depth]
  for j,child in enumerate(mat@z):
   if self.thermal_cap and max(child[evaluate.px.obs])>45:continue
   if depth+1==end:key=round(float(child[9]),10)
   else:
    r=child
    for m,_ in self.blocks[depth+1:]:
     r=(m@r).min(axis=0)
    key=round(float(r[9])-1e-11*max(1.,abs(r[9])),10)
   heapq.heappush(heap,(key,path+(idx[j],),child))
def norm_bound(limit):
 def ev(m,L,ini):
  counts_used['norm_checks']+=1
  return diag_eval(m,L,ini,limit,2)
 return ev
def combo(arm):
 assert arm in ('Core','CoreNoCum','CoreNoPrefix','CoreNoQueue','CoreList','CoreListScan','CoreNoPotential','CoreRefCredit','CoreNoDiscount','Integer','Forward','Norm','CoreScan','Scan')
 ctx=ExitStack()
 def apply(obj,key,value):ctx.enter_context(patch.object(obj,key,value))
 if arm.startswith('Core') or arm=='Integer':
  quota.controls('Integer',apply,source_variant)
  for obj,key in [(x,'quotas'),(four,'bounded_frontier')]:
   def counted(*a,_f=getattr(obj,key),_k=key,**kw):
    counts_used[_k]+=1
    return _f(*a,**kw)
   apply(obj,key,counted)
 if arm in ('CoreList','CoreListScan'):
  include('lists')
  use_lists(apply)
 elif arm=='CoreNoQueue':
  include('queues')
  ctx.enter_context(noheap('BatchAll'))
 elif arm.startswith('Core') or arm=='Forward':
  apply(RankedPaths,'__init__',short_init)
  apply(RankedPaths,'iter_until',forward_iter)
 if arm.startswith('Core') or arm=='Norm':
  # records() bypasses limits.evaluator at 80 C. Intercept both paths.
  apply(x.cm,'evaluate',norm_bound(80.))
  apply(limits,'evaluator',lambda base,px,limit:norm_bound(limit))
 if arm in ('CoreNoCum','CoreNoPrefix'):
  ctx.enter_context(dpatch(arm[4:]))
 if arm in ('CoreNoPotential','CoreRefCredit','CoreNoDiscount'):
  include('potential')
  ctx.enter_context(ppatch(arm[4:]))
 if arm in ('CoreScan','Scan','CoreListScan'):
  include('scan')
  ctx.enter_context(scan_patch(arm))
 return ctx

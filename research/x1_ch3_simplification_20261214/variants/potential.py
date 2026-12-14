from compact import search
from mapping_diversity import policy
pot=policy.potential
pp=inspect.getsource(pot)
disc=pp[pp.index('    busy='):pp.index('    choices=')]
noload=source_variant(pot,[(disc,'    room=duration+np.maximum(0,j[:,2]-end-2)\n')])
notemp=source_variant(pot,[('cost=(px.inc[kinds]+thermal[None,:]*(px.bs[kinds]-px.ib)*px.dur[kinds]/10000)','cost=px.inc[kinds]')])
def ppatch(m):
 if m=='Base':return contextlib.nullcontext()
 v={'NoDiscount':noload,'NoPotential':lambda *a:0.,'RefCredit':notemp}[m]
 e=ExitStack()
 for cls in [search.ForecastSearch,search.RecipeRepresentatives]:
  e.enter_context(patch.object(cls,'potential',staticmethod(v)))
 return e
def pot_test(tags):
 first=run_case(tags[0]);checkref(first)
 trial(tags,['Base','NoPotential','NoDiscount','RefCredit'],ppatch,1,False)

"""Bind the frozen NX prefix fields by name and preserve decimal certification limits."""
from hashlib import sha256
from inspect import getsource
from textwrap import dedent

import campaign

SEED = (
    "Prefix((),0.,0.,0.,self.initial)",
    "Prefix(recipe=(),energy=0.,risk=0.,drain=0.,x=self.initial)",
)
CHILD = (
    "Prefix(p.recipe+(a,),p.energy+e,max(p.drain,d),risk,x)",
    "Prefix(recipe=p.recipe+(a,),energy=p.energy+e,risk=risk,drain=max(p.drain,d),x=x)",
)
LIMIT = ("self.limit=int(c[\"limit_C\"])", "self.limit=float(c[\"limit_C\"])")
TRACE = (
    "prefixes=list(chosen.values())",
    "observer(window,children,chosen,width,methods,saturation)\n        prefixes=list(chosen.values())",
)

def bind(method, edits, observer=None):
    source = dedent(getsource(method))
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError(f"Frozen source changed: {before}")
        source = source.replace(before, after)
    scope = vars(campaign).copy()
    if observer is not None:
        scope["observer"] = observer
    exec(compile(source, f"<frozen-campaign:{method.__name__}>", "exec"), scope)
    return scope[method.__name__]

class CorrectedPlanner(campaign.Planner):
    __init__ = bind(campaign.Planner.__init__, (LIMIT,))
    beam = bind(campaign.Planner.beam, (SEED, CHILD))

def traced_beam(planner, guided, repeat, observer):
    beam = bind(campaign.Planner.beam, (SEED, CHILD, TRACE), observer)
    return beam(planner, guided, repeat, lambda: 0.0)

def provenance():
    from pathlib import Path
    path = Path(campaign.__file__)
    return {"source_sha256": sha256(path.read_bytes()).hexdigest(),
            "edits": [SEED, CHILD, LIMIT], "field_order": list(campaign.Prefix.__dataclass_fields__)}

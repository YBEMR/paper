"""Initialize the frozen power families on the sampled clock domain."""
from functools import lru_cache

from electrical import AlignedElectric, CLOCKS
from physics_scan import gammas

SHAPES=gammas()

class Electric(AlignedElectric):
    def __init__(self,pair,profile,permission,gamma="equal"):
        super().__init__(("ResNet50",pair),profile)
        self.permission=permission
        self.gamma=gamma
        self.clocks=(CLOCKS[0],(CLOCKS[1][-1],) if permission=="fixed" else CLOCKS[1])

    def multiplier(self,task,dev,f):
        spec=SHAPES[self.gamma]
        if isinstance(spec,tuple):
            return spec[self.tasks.index(task)+(2 if dev=="dla" else 0)]
        category="A" if task==self.tasks[0] else "B"
        marked=(category+dev[0]==spec or spec=="split" and category+dev[0] in ("Bg","Ad"))
        curve=self.model.curves[(dev,f)]
        return curve.u["MEDIUM" if marked else "HIGH"]

    @lru_cache(maxsize=None)
    def shape(self,task,dev,f):
        depth,activity=super().shape(task,dev,f)
        return depth,activity*self.multiplier(task,dev,f)

@lru_cache(maxsize=None)
def electric(pair,profile,permission,gamma="equal"):
    return Electric(pair,profile,permission,gamma)

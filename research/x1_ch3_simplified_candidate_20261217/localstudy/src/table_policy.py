"""Standalone G policy with precomputed reference savings; no research sweep."""
import numpy as np
from additive import Additive
from priority import benefit,workload,score_table
class TablePolicy(Additive):
    def __init__(self):
        super().__init__('G')
    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        keep,info=super().map_candidates(menus,modes,j,H,entry,plant,ini,case,limit,deadline)
        self.config={id(z['plan']):tuple(m[i] for m,i in zip(menus,z['path'])) for z in keep}
        self.tab=None
        return keep,info
    def potential(self,j,plan,scene_ticks,segments,thermal,px):
        if self.tab is None:
            self.tab=benefit(px)
            self.sc=j[:,0]//scene_ticks
            self.load={}
        idx=self.config[id(plan)]
        for q in idx:
            if q not in self.load:self.load[q]=workload(q,px)
        ratios=np.array([self.load[q] for q in idx])/10000.
        return score_table(j,plan,self.sc,ratios,self.tab)

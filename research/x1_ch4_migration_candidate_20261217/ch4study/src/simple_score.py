"""Zero-price mapping score without any dual breakpoints or price sweep."""
import numpy as np

class SimpleScore:
    def __init__(self, case, plant, initial, jobs, px):
        self.S = len(case['counts'])
        self.K = len(case['counts'][0])
        self.labels = self.K*(jobs[:,0]//(case['scene_s']*10000)) + jobs[:,1]
        self.best = []
        for u,(lo,hi) in enumerate(((0,8),(8,12))):
            f = slice(lo,hi)
            energy = (px.dur[:,f]/10000)*(px.act[:,f] + px.idle[f] - px.idle[lo]
                           + plant.beta*initial[u+1]*(px.bs[:,f] - px.ib[lo]))
            self.best.append(energy.min(axis=1))

    def score(self, mapping):
        labels = self.labels + (self.K*self.S)*mapping.astype(np.int64)
        n = np.bincount(labels,minlength=2*self.K*self.S).reshape(2,self.S,self.K)
        return float(sum((counts @ row).sum() for counts,row in zip(n,self.best)))

"""Exact fixed-mapping tiny frequency-path fixture with a frozen temperature guide."""
from itertools import product
from math import ceil

from models import Electric, OUT, REG
from study import csv_save

TICK = .0001
SWITCH = round(REG["switch_s"] / TICK)
HORIZON = 4800
RELEASES = (200, 245, 460, 850, 1120)
KINDS = (0,1,1,0,1)
DEADLINES = tuple(r+2600 for r in RELEASES)

class Fixture:
    def __init__(self, el, entry, feedback):
        self.el = el
        self.clocks = el.clocks[0]
        self.beta = el.slopes(feedback)
        self.slope = 8 / (HORIZON*TICK)
        self.bias = entry - REG["anchor_C"]

    def interval(self, start, stop, index):
        a,b=start*TICK,stop*TICK
        f=self.clocks[index]
        integral=self.bias*(b-a)+.5*self.slope*(b*b-a*a)
        return self.el.base((f,self.el.clocks[1][-1]))[1]*(b-a)+self.beta[f]*integral

    def transition(self, i, end, previous, choice):
        f=self.clocks[choice]
        main,power=self.el.shape(self.el.tasks[KINDS[i]],"gpu",f)
        delay=SWITCH*(previous!=choice)
        start=max(RELEASES[i],end+delay)
        stop=start+ceil(main/TICK)
        if stop>DEADLINES[i]:
            return None
        switch=start-delay
        cost=(self.interval(end,switch,previous)+self.interval(switch,stop,choice)
              + power*main + delay*TICK*REG["switch_w"][0])
        return stop,cost

    def score(self, route):
        total=0.
        end=old=0
        for i,new in enumerate(route):
            v=self.transition(i,end,old,new)
            if v is None:
                return None
            end,cost=v
            total+=cost
            old=new
        return total+self.interval(end,HORIZON,old)

    def optimize(self):
        states={(0,0):[(0.,())]}
        for i in range(len(RELEASES)):
            next_states={}
            for (end,old), best in states.items():
                for new in range(len(self.clocks)):
                    found=self.transition(i,end,old,new)
                    if found is None:
                        continue
                    when,energy=found
                    bucket=next_states.setdefault((when,new),[])
                    bucket.extend((value+energy,route+(new,)) for value,route in best)
                    bucket.sort()
                    del bucket[2:]
            states=next_states
        final=[(v+self.interval(end,HORIZON,clock),r)
               for (end,clock),items in states.items() for v,r in items]
        return sorted(final)[:2]

def main():
    rows=[]
    for task,entry in product(("UNet","ResNet34-SSD"),(55,80)):
        el=Electric("MAXN",("ResNet50",task))
        ordinary=Fixture(el,entry,"zero").optimize()[0][1]
        for feedback in REG["feedback"]:
            f=Fixture(el,entry,feedback)
            best,second=f.optimize()
            candidates=[(value,route) for route in product(range(len(f.clocks)),repeat=len(KINDS))
                        if (value:=f.score(route)) is not None]
            check=sorted(candidates)[:2]
            assert all(abs(a[0]-b[0])<1e-12 for a,b in zip((best,second),check))
            rows.append(dict(task=task,guide_entry_C=entry,feedback=feedback,
                             best_J=best[0],second_J=second[0],gap_J=second[0]-best[0],
                             regret_ordinary_J=f.score(ordinary)-best[0],different=ordinary!=best[1],
                             best_MHz="/".join(str(f.clocks[i]) for i in best[1]),
                             second_MHz="/".join(str(f.clocks[i]) for i in second[1]),
                             ordinary_MHz="/".join(str(f.clocks[i]) for i in ordinary),
                             feasible_paths=len(candidates)))
    csv_save("clock_fixture.csv",rows)
    print("Fixed mapping frequency fixture:",len(rows),flush=True)
if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    main()

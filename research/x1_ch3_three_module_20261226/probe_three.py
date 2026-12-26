"""Post hoc stage substitutions ONLY on the missed feasible inputs.
No clocks or observations from this program enter the paired benchmark.
"""
import csv,sys,lzma,json
from pathlib import Path
from functools import lru_cache
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ROOT,d,SLIM,cases,dim
from archive_three import records
sys.path.insert(0,str(d.F))
import run
assert Path(run.__file__)==d.F/'run.py'
sys.path[:0]=[str(ROOT),str(SLIM)]
import timed,three
from method import s,px,local,rescue
regular=three.build_menu
regular_mode=local.modes
score=three.ScoreOnly

@lru_cache(None)
def menus(n,dl,tail):
    jobs=local.context(n,dl,tail)[0]
    count=s.single_class_counts(jobs,px.dur)
    forced=bool(count[0,8:].max()==0)
    def rule(more):
        return s.Rule(levels=three.LEVELS,keep=3 if more else 2,unique=int(not more)).active(2)
    original=regular(n,dl,tail)
    try:
        s.recommended.phased=s.normal
        assert original==s.menu_once(n,dl,tail,rule(False))
        wide=s.menu_once(n,dl,tail,rule(forced))
    finally:
        s.recommended.phased=s.phased
    aligned=s.menu_once(n,dl,tail,rule(False))
    slim=s.menu_once(n,dl,tail,rule(forced))
    middle=()
    if forced and not original:middle=rescue(n,dl,tail,count)[0]
    if forced and not slim:
        assert not original
        slim=middle
    log=dict(n=n,forced=forced,regular=len(original),wide=len(wide),special=len(aligned),
             half_only=len(middle) if not original else None,slim=len(slim))
    return log,original,middle,slim,aligned

def test(c,kind):
    # Calculate a replacement ordering separately. The screening code still
    # performs zero trials. Record the cost in local calls by the external ranker.
    local_counts=[]
    class TrialOrder(score):
        def beam(self,kind,width):
            ranker=s.Layers(self.ms,self.md,self.j,self.H,self.cl,self.plant,self.ini,self.c)
            beam=ranker.beam(kind,width)
            local_counts.append(len(ranker.trials))
            return beam
    def replace(n,dl,tail):
        _,m,half,old,aligned=menus(n,dl,tail)
        if kind=='half':return m or half
        if kind=='slim_fill':return m or old
        if kind=='slim_menus':return old
        if kind=='special':return aligned
        assert kind=='trials'
        return m
    try:
        three.build_menu=replace
        if kind in ('slim_fill','slim_menus','special'):local.modes=s.assignment
        if kind=='trials':three.ScoreOnly=TrialOrder
        r,plans,v=three.solve(c)
        h=r['winner']
        return dict(status=r['status'],checks=r['checks'],local=sum(local_counts),winner=h,plan=plans.get(h),cert=v.get(h))
    finally:
        three.build_menu=regular
        local.modes=regular_mode
        three.ScoreOnly=score

def main():
    with (ROOT/'tables/feasibility.csv').open() as f:
        targets={v['tag'] for v in csv.DictReader(f) if v['classification']=='feasible' and 'Three' not in v['solved_by']}
    assert {dim(t) for t in targets}=={2}
    timed.e.config(2)
    log={}
    for t,q in records():
        if t not in targets:continue
        c=cases[t]
        orig,slim=[q['outputs'][a]['row'] for a in ('Three','Slim')]
        m=[menus(tuple(n),10*c['deadline_ms'],10*c['tail_ms'])[0] for n in c['counts']]
        assert [z['regular'] for z in m]==orig['menu'] and [z['slim'] for z in m]==slim['menu']
        assert orig['status'] in ('empty','timing')
        variants=['half','slim_fill'] if orig['status']=='empty' else ['trials']
        if any(z['forced'] for z in m):variants+=['special','slim_menus']
        log[t]=dict(tag=t,menus=m,tests={k:test(c,k) for k in variants})
        if len(log)%40==0:print('diagnoses',len(log),flush=True)
    assert set(log)==targets
    with lzma.open(ROOT/'raw/diagnostics.jsonl.xz','wt',preset=4) as f:
        for t in sorted(log):
            f.write(json.dumps(log[t],separators=(',',':'),allow_nan=False,default=three.cm.serial)+'\n')
    print('PASS post hoc',len(log))

if __name__=='__main__':main()

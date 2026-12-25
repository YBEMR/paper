"""Additional factorial diagnosis only. Neither variant affects the primary study."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import mpf as mp
from mpf import *
from functools import lru_cache
from proposed import single_class_counts
@lru_cache(None)
def keep_new(n,dl,tail,an,el):
    forced=len(n)==2 and single_class_counts(local.context(n,dl,tail)[0],px.dur)[0,8:].max()==0
    op=experiment.rules['G' if forced else 'U2'].active(len(n))
    return individual.menu_once(n,dl,tail,op)
def driver(k,a):
    launch(k)
    assert a in ('Drop98','KeepNew')
    local.modes=recommended.assignment
    st.menu=individual.factory(k,'Drop98') if a=='Drop98'else keep_new
    tags=sorted(t for t in main if t.startswith(f'F{k}_'))
    random.Random(76235+k).shuffle(tags);start=time.perf_counter()
    for i,t in enumerate(tags,1):
        if output(a,t).exists():continue
        c=main[t];assert len(c['counts'])==2
        z=mp.lean(c,'R8x4',True)
        assert z.get('local',0)<=16 and z.get('tuned',0)<=4 and z.get('checks',0)<=384
        z.update(arm=a,tag=t);write(a,t,z)
        if i%25==0:print(k,a,i,round(time.perf_counter()-start,1),flush=True)
if __name__=='__main__':driver(int(sys.argv[1]),sys.argv[2])

from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from clock_w import *
import recommended
from collect import conf,allw,get
@lru_cache(None)
def tunedfn(a):
    @lru_cache(None)
    def inner(n,dl,tail,analytical,electrical):
        if a=='B':return proposed.candidate_menu(n,dl,tail)
        return recommended.menu(n,dl,tail)
    return inner
def run1(c,a,engine):
    local.modes=base_modes if a=='B'else recommended.assignment
    st.menu=tunedfn(a)
    return engine(c,'R8x4',True)
def verify_clock(name,tags,coreslot,reps=5):
    if hasattr(os,'sched_setaffinity'):
        cp=sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{cp[coreslot%len(cp)]})
    init(2);engine=curves.prepare();opts=['B','Global']
    for t in ['D2_19_17','V2_5_01']:
        for a in opts:run1(allw[t],a,engine)
    rng=random.Random(88026+len(tags))
    saved={t:get(t)for t in tags}
    kind={t:('new19'if not saved[t]['B']['winner']else 'common19')if t in conf else group(t)for t in tags}
    with (D/'mainbench'/(name+'.csv')).open('w',newline='')as f:
        w=None
        for j in range(reps):
            rng.shuffle(tags)
            for t in tags:
                rng.shuffle(opts)
                for pos,a in enumerate(opts):
                    v=run1(allw[t],a,engine)
                    dr.compare(v,saved[t][a])
                    assert v['menu']==saved[t][a]['menu']
                    r=dict(tag=t,group=kind[t],arm=a,rep=j+1,order=pos,**{x:v[x]for x in ['wall','cpu','local','raw','tuned','certs','checks','winner','status','menu']},
                             J=s.wl(v,'J'),**{'stage_'+x:v['stages'].get(x,0)for x in 'setup lower menu candidate construct nomination certificate refine'.split()})
                    if w is None:w=csv.DictWriter(f,fieldnames=list(r));w.writeheader()
                    w.writerow(r);f.flush()
                print(j,t,flush=True)
if __name__=='__main__':
    k=int(sys.argv[1])
    m=list_tags();m['confirm']=[t for t in conf if t.startswith('Vfy_19')and get(t)['Global']['winner']]
    z=list(m)[k];verify_clock(z,m[z],k*2)

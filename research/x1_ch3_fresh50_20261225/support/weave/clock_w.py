from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from revised import *
import candidate
@lru_cache(None)
def maker(a):
    @lru_cache(None)
    def f(n,dl,tail,analytic,electrical):
        if a=='B':return proposed.candidate_menu(n,dl,tail)
        return candidate.menu(n,dl,tail,global_bound=(a=='GM'))
    return f
def run(c,a,engine):
    local.modes=base_modes if a=='B'else candidate.assignment
    st.menu=maker(a)
    return engine(c,'R8x4',True)
def list_tags():
    return dict(ordinary=[t for t in bench if len(prev[t]['counts'][0])==2],
       tight=[t for t in prev if t.startswith('D2_19_')],near=[t for t in last if t.startswith('Y_22_')])
def group(t):
    if t in seven:return 'recovered'
    if t.startswith('D2_19_'):return 'existing19' if ref(t)['winner']else 'impossible19'
    if t.startswith('Y_22_'):return 'near22'
    return 'ordinary'
def clock(which,reps):
    if hasattr(os,'sched_setaffinity'):
        cp=sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{cp[['ordinary','tight','near'].index(which)*3%len(cp)]})
    init(2);engine=curves.prepare()
    opts=['B','GM','Max'];ts=list_tags()[which]
    for a in opts:
        for t in ['D2_19_17','V2_5_01']:run(allcases[t],a,engine)
    rng=random.Random(3261+len(ts));seen={}
    kind={t:group(t)for t in ts}
    with (D/'bench'/(which+'.csv')).open('w',newline='')as file:
        w=None
        for r in range(reps):
            rng.shuffle(ts)
            for t in ts:
                rng.shuffle(opts)
                for order,a in enumerate(opts):
                    v=run(allcases[t],a,engine)
                    if a=='B':dr.compare(v,ref(t))
                    if (D/'revised'/(t+'.gz')).exists()and a!='B':dr.compare(v,rd(D/'revised'/(t+'.gz'))[a])
                    assert v['winner']==seen.setdefault((t,a),v['winner'])
                    row=dict(tag=t,group=kind[t],arm=a,rep=r+1,order=order,**{x:v[x]for x in ['wall','cpu','local','raw','tuned','certs','checks','winner','status','menu']},
                             J=s.wl(v,'J'),**{'stage_'+x:v['stages'].get(x,0)for x in 'setup lower menu candidate construct nomination certificate refine'.split()})
                    if w is None:w=csv.DictWriter(file,fieldnames=list(row));w.writeheader()
                    w.writerow(row);file.flush()
                print(r,t,flush=True)
if __name__=='__main__':clock(sys.argv[1],int(sys.argv[2]))

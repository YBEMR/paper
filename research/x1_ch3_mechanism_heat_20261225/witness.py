"""Explain all unsolved 80 C cases. A one-off witness is never added to a solver's score."""
from pathlib import Path
import sys
from functools import lru_cache
from collections import Counter
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import summary as s

def entry():
    t='N2_120_19_25'
    return t,s.d.read(P/'inputs.json')[t]

def build():
    import audit as a
    rv,np=a.rv,a.np
    t,c=entry()
    key=(c['plant'],35,None)
    dur=rv.physics(key)[4]
    assert np.column_stack([dur[:,:8].min(axis=1),dur[:,8:].min(axis=1)]).tolist()==[[60,191],[152,180]]
    results=[]
    for r in s.read(s.T/'coverage.csv'):
        tag=r['tag']
        if r['status']=='ok':
            code='certified_by_Both'
        elif r['relaxed_feasible']=='0':
            code='infeasible_in_relaxation'
        else:
            assert tag==t
            code='feasible_witness_missed'
        results.append(dict(tag=tag,series=tag.rsplit('_',1)[0],Both=r['status'],classification=code))
    j,H=rv.calendar(c)
    tasks=j.tolist()
    pk,up,inlet,cl,ini=a.history(key,c['history_period'],c['entry_clock'],80)
    assert list(cl)==[6,11]
    # Search for one witness only. GPU starts with a 5-tick switch from mode 6.
    # Use fastest modes, prefer DLA for class 1. Avoid the other last finish.
    # The full ledger checks ALL postprocessor collisions and other constraints.
    @lru_cache(None)
    def find(i,g,d):
        if i==len(tasks):return ()
        _,k,due,_,ready=tasks[i]
        for mode,prev,other in ([(11,d,g),(7,g,d)] if k else [(7,g,d)]):
            length=int(dur[k,mode])
            start=max(prev,ready)
            if abs(start+length-other)<2:start=other+2-length
            end=start+length
            if end+2>due:continue
            ans=find(i+1,end,d) if mode==7 else find(i+1,g,end)
            if ans is not None:return ((mode,start,end),)+ans
    plan=np.array(find(0,5,0),dtype=np.int64)
    dt,codes,sw=rv.ledger(j,plan,H,cl,key)
    J,peak,upper,ref,sub=rv.integrate(key,dt,codes,ini,80)
    assert upper<=80
    obj=dict(tag=t,jobs=rv.digest(j),schedule=rv.digest(plan),J=J,peak_sample_C=peak,upper_C=upper,
             reference_J=ref,switches=sw,history_upper_C=up,columns=['mode','start_tick','end_tick'],plan=plan.tolist())
    s.d.write(P/'witness.json',obj)
    s.write('feasibility.csv',results)
    print(Counter(z['classification']for z in results),obj['schedule'])

def verify():
    import solver as v
    t,c=entry()
    v.e.config(2)
    v.cm.limit=80
    plant,cl,ini,h,j,H=v.formal.setup(c)
    w=s.d.read(P/'witness.json')
    plan=v.np.array(w['plan'],dtype=v.np.int64)
    assert w['tag']==t and w['schedule']==v.x.schedule_hash(plan) and w['jobs']==v.x.schedule_hash(j)
    v.cm.validate(j,plan,H,cl)
    L=v.cm.ledger(j,plan,H,cl)
    z,_=v.cm.evaluate(c['plant'],L,ini)
    assert z['safe'] and abs(z['J']-w['J'])<1e-6 and abs(z['upper']-w['upper_C'])<1e-6
    print('witness replay',z)

if __name__=='__main__':
    if sys.argv[1]=='build':build()
    elif sys.argv[1]=='check':verify()
    else:raise ValueError()

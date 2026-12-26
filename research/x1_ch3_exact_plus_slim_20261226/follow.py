"""Second, explicitly exploratory batch. New validation outcomes never enter either grid."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import spec as pilot
from spec import *
extra={
 'Twin':Choice(front='R',width=2,dp='Init'),
 'Lean':Choice(menu='Quota',front='R',dp='Init'),
 'Lean2':Choice(menu='Quota',front='R',width=2,dp='Init')
}
V={**V,**extra}
ind={**ind,'Twin':ind['Short'],'Lean':'I_Lean','Lean2':'I_Lean'}
ref={**ref,**{a:'R_'+a for a in extra}}
C={**C,**extra,'Repeat':V['ExactPlus'],'I_Lean':independent(extra['Lean']),
   **{ref[a]:reference(c)for a,c in extra.items()}}
assert all(C[ind[a]]==independent(v) and C[ref[a]]==reference(v)for a,v in V.items())
cases=dict(cases)
def validation():
    rng=random.Random(20261226287)
    known=set(seen)|set(map(key,cases.values()))
    todo={}
    for k in (2,4):
        population=grid(k)
        base=next(c for c in cases.values()if len(c['counts'][0])==k and len(c['counts'])==2)
        groups=([('tight21',128,21,2,35),('tight23',128,23,2,35),('load',160,35,2,35),
                 ('long',128,35,8,35),('warm',144,35,2,40)]if k==2 else [('four',160,35,4,35)])
        for i in range(1,51):
            while True:
                z=[];attempt={}
                while len(z)<8:
                    a=rng.choice(population)
                    if not z or a!=z[-1]:z.append(a)
                for name,r,dl,n,amb in groups:
                    t=f'New_{name}_{i:02d}'
                    attempt[t]=dict(base,id=t,ambient_C=amb,deadline_ms=dl,counts=[project(x,r)for x in z[:n]])
                if any(key(c)in known or c['counts'][0]==c['counts'][1]for c in attempt.values()):continue
                known.update(map(key,attempt.values()));todo.update(attempt)
                break
    assert len(todo)==300
    return todo
new=validation()
cases.update(new)
assert len(set(map(key,cases.values())))==2600
def dim(t):return len(cases[t]['counts'][0])
queue=[*pilot.queue,*sorted(new,key=lambda t:rank([20261226288,t]))]
def paired(t):
    if t in new:z=list(V)
    else:
        z=['Repeat',*extra]
        if t in scenes:z+=['I_Lean']
        if t in hset:z+=[ref[a]for a in extra]
    return sorted(z,key=lambda a:rank([20261226289,t,a]))
def dispatch():
    return canon(dict(extra=extra,ind=ind,ref=ref,order=rank([[t,paired(t)]for t in queue]),validation=new))+'\n'
if __name__=='__main__':
    f=root/'follow.json'
    if f.exists():assert f.read_text()==dispatch()
    else:f.write_text(dispatch())
    print(len(new),len(V),len(C),sum(len(paired(t))for t in queue))

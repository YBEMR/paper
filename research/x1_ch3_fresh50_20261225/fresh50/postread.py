from pathlib import Path
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from analysis50 import *
def run(audit=True):
    if audit:import audit50 as verify
    db={};detail=[];tab=[];checked=[]
    for t in main:
        data={}
        for a in ['Global','Drop98','KeepNew','Both']:
            v=load(D/a/(t+'.gz'));data[a]=v;db[t,a]=compute(t,a,v)
            if audit and a in ('Drop98','KeepNew'):checked.append(verify.verify(t,a,v))
        assert len({v.get('jobs')for v in data.values() if v.get('jobs')})<=1
        m=db[t,'Both']['J'];g=db[t,'Global']['J']
        z=dict(tag=t,counts=main[t]['counts'],overlap=len(set(data['Global'].get('picks',[]))&set(data['Both'].get('picks',[]))),**{k:value(v)for k,v in data.items()})
        for a in ['Drop98','KeepNew','Both']:z['vs_global_'+a]=pct(z[a],g)
        z.update(change='loss' if m and g and pct(m,g)<-1e-6 else 'gain'if m and g and pct(m,g)>1e-6 else 'tie'if m and g else 'failure')
        detail.append(z)
    for g,ts in list(groups.items())+[(kind,[q['tag']for q in detail if q['change']==kind])for kind in ('loss','gain','tie')]:
        for a,b in [('Drop98','Global'),('KeepNew','Global'),('Both','Global'),('Both','Drop98'),('Both','KeepNew')]:
            z=compare(db,ts,a,b,g)
            tab.append(z)
            if g in ('total','K2','K4','loss'):print(g,a,b,z['ok'],z['ref_ok'],z['better'],z['equal'],z['worse'],round(z['mean'],5))
    save('postcase.csv',detail);save('poststats.csv',tab)
    if audit:
        assert len(checked)==1000
        save('postaudit.csv',checked)
        print('audited',len(checked))
if __name__=='__main__':run('--read'not in sys.argv)

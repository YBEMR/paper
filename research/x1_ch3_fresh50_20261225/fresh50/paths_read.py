"""Summarize within-input differences and verify every released witness for the supplemental path study."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent;sys.path.insert(0,str(P))
from analysis50 import *
def solve_summary(audit=True,partial=False):
    if audit:import audit50 as checker
    db={};rfull=[];audit_rows=[];deltas=[]
    arms=[f'Limit{i}'for i in range(1,5)]
    for t in allc:
        f=D/'Paths'/(t+'.gz')
        if partial and not f.exists():continue
        r=load(f);v4=r['results']['Limit4'];ref=load(D/('Scale'if t in scale else 'Both')/(t+'.gz'))
        assert v4['winner']==ref['winner'] and v4['status']==ref['status']
        assert set(r['results'])==set(arms)
        assert set(r['plans'])=={z['winner']for z in r['results'].values() if z['winner']}
        assert set(z['order']for z in r['results'].values())==set(range(4))
        for q,a in enumerate(arms,1):
            v=r['results'][a]
            if v['winner']:v['plan']=r['plans'][v['winner']]
            assert v.get('picks',[])==v4.get('picks',[])[:q],(t,a,v.get('picks'),v4.get('picks'))
            if audit:audit_rows.append(checker.verify(t,a,v))
            z=compute(t,a,v)
            assert 0<z['cpu'] and (z['tuned']or 0)<=q and (z['checks']or 0)<=384
            db[t,a]=z;rfull.append(dict(z,order=v['order']))
        item=dict(tag=t,n=len(allc[t]['counts']),**{a:db[t,a]['J']for a in arms})
        item.update(**{a+'_extra_pc':-pct(item[a],item['Limit4'])if item[a] and item['Limit4'] else None for a in arms[:-1]})
        deltas.append(item)
    arrays={**groups,'long':list(scale),'heat':list(heat)}
    for n in range(3,9):arrays[f'Q{n}']=[t for t in scale if t.startswith(f'Q{n}_')]
    ss=[]
    for name,ts in arrays.items():
        if any((t,'Limit4')not in db for t in ts):continue
        for q,a in enumerate(arms):
            values=[db[t,a]['cpu']for t in ts]
            ref4=[db[t,'Limit4']['cpu']for t in ts]
            z=compare(db,ts,'Limit4',a,name)
            dif=[(t,-pct(db[t,a]['J'],db[t,'Limit4']['J']))for t in fixed(db,ts,[a,'Limit4'])]
            vu=[v for t,v in dif]
            gap=sum(x>0.1 for x in vu);gt=sum(x>1.0 for x in vu)
            prev=compare(db,ts,a,arms[max(q-1,0)],name)
            ct=dict(z,cpu=avg(values),cpu_ref4=avg(ref4),cpu_saved=100*(1-sum(values)/sum(ref4)),extra_mean=avg(vu),max_extra=max(vu,default=None),extra01=gap,extra1=gt,
                max_id=max(dif,key=lambda v:v[1])[0]if vu and max(vu)>1e-6 else '',step_mean=prev['mean'],step_better=prev['better'],step_added=prev['only_method'],step_n=prev['paired'])
            ss.append(ct)
            if name in ('total','long','heat','K4','K2'):print(name,a,z['ref_ok'],z['only_method'],z['only_ref'],z['better'],round(z['mean'],5),round(ct['cpu_saved'],3),round(ct['max_extra'],4),ct['max_id'],gap,gt,flush=True)
    if partial:return
    assert len(rfull)==3288 and len(deltas)==822
    if audit:
        assert len(audit_rows)==3288;save('pathaudit.csv',audit_rows)
    else:
        aud={(v['tag'],v['arm']):v for v in read(T/'pathaudit.csv')}
        assert len(aud)==3288
        for r in rfull:
            v=aud[r['tag'],r['arm']]
            assert v['winner']==(r['winner']or '')and v['status']==r['status']
            if r['winner']:assert abs(float(v['J'])-r['J'])<1e-6 and float(v['upper_C'])<=float(v['limit_C'])
    save('pathstats.csv',ss);save('pathrecords.csv',rfull);save('pathdelta.csv',deltas)
if __name__=='__main__':solve_summary('--read'not in sys.argv,'--partial'in sys.argv)

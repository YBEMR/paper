"""Nomination alone. No access to retimed plans or their certificates."""
import numpy as np
import policy
ARMS=('G','Table','Energy','Order','Slack','Catalog','NoSwitch')
def benefit(px,switch=True):
    """B[k,f,w] in J. w in 0.1 ms ticks. Same-device alternatives only."""
    d=int(px.dur.max())+5
    c=np.zeros((len(px.dur),12,d+1))
    for k in range(len(px.dur)):
        for f in range(12):
            for g in (range(8) if f<8 else range(8,12)):
                ch=bool(switch and g!=f)
                t=px.dur[k,g]+5*ch
                gain=px.inc[k,f]-(px.inc[k,g]+.000375*ch)
                c[k,f,t]=max(c[k,f,t],gain)
    return np.maximum.accumulate(c,axis=-1)
def workload(q,px):
    K=len(px.dur);g,d=q[:2]
    quota=np.asarray(q[2:2+K]);n=np.asarray(q[-K:])
    return (int((n-quota)@px.dur[:,g]),int(quota@px.dur[:,d]))
def score_table(j,p,sc,load,tab,rule='Table'):
    k=j[:,1]; f,s,e=p.T
    if rule=='Catalog':return float(tab[k,f,-1].sum())
    room=j[:,2]-e-2
    if rule!='Slack':room=room*(1.-load[sc,(f>=8).astype(int)])
    w=np.minimum(np.floor((e-s)+room+1e-9).astype(int),tab.shape[-1]-1)
    return float(tab[k,f,w].sum())
def unique(order,cert):
    used=set();out=[]
    for k in order:
        m=cert[k]['mapping']
        if m not in used:
            out.append(k);used.add(m)
            if len(out)==4:break
    return out
def nominate(j,case,events,plans,cert,px):
    seeds=[z['id'] for z in events]
    safe=[k for k in seeds if cert[k]['safe']]
    sc_len=case['scene_s']*10000; sc=j[:,0]//sc_len; n=len(case['counts'])
    tab=benefit(px); off=benefit(px,False)
    vals={};verify=[];W={}
    for ev in events:
        key=ev['id'];p=plans[key];freq,start,end=p.T
        load=np.array([W.setdefault(tuple(q),workload(q,px)) for q in ev['origin']])
        actual=np.bincount(2*sc+(freq>=8),weights=end-start,minlength=2*n).reshape(n,2)
        assert np.array_equal(actual,load*case['scene_s']) and np.all(load<=10000)
        assert np.all(j[:,2]>=end+2)
        load=load/10000.
        G=policy.potential(j,p,sc_len,n,np.zeros(12),px)
        bon={arm:score_table(j,p,sc,load,off if arm=='NoSwitch' else tab,arm) for arm in ('Table','Slack','Catalog','NoSwitch')}
        assert G==bon['Table'],(key,G,bon['Table'])
        bon.update(G=G,Energy=0.)
        vals[key]={a:cert[key]['J']-v for a,v in bon.items()}
        vals[key]['Order']=len(verify)
        verify.append(dict(seed=key,max_load=load.max(),template_pairs=2*n,requests=len(j),G=G,Table=bon['Table']))
    picks={}
    for arm in ARMS:
        if safe:order=sorted(safe,key=lambda k:(vals[k][arm],k))
        else:order=sorted(seeds,key=lambda k:(cert[k]['peak'],cert[k]['J'],k))
        picks[arm]=unique(order,cert)
    assert picks['G']==picks['Table']
    return picks,vals,verify,safe

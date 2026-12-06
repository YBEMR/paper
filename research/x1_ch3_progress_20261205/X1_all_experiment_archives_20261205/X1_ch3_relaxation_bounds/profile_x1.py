import numpy as np, math, time, itertools

from scipy.optimize import milp, Bounds, LinearConstraint

from scipy.sparse import coo_matrix

from scipy.linalg import expm

from functools import lru_cache

dur=np.array([[99,86,81,73,69,66,62,60,323,265,219,191],[338,287,267,224,208,186,167,152,332,265,212,180]])

fg=np.array([522.75,624.75,675.75,828.75,905.25,1032.75,1198.5,1377.])

fd=np.array([550,750,1050,1395.2])

idle=np.r_[.3+.15*(fg-fg[0])/(fg[-1]-fg[0]),.125+.175*(fd-fd[0])/(fd[-1]-fd[0])]

ib=np.r_[.004+.004*(fg-fg[0])/(fg[-1]-fg[0]),.003+.003*(fd-fd[0])/(fd[-1]-fd[0])]

act=np.array([[3.1318610800967086,3.648284456612741,3.8867332691247736,4.663492848320482,5.214464293499987,6.4144711840188835,8.154023973768162,10.678949170420548,.752805998223091,1.1814810043868933,2.0079912130277027,3.2656375944091196],[3.2671660661963347,3.8787913094805173,4.199514336835499,5.338557196682765,6.076068572257458,7.845594689294953,10.589024644944331,14.35664241229705,1.0015796685591678,1.5719154145635499,2.671555723999435,4.344806267701067]])

bs=np.array([[.016670603702173326,.014371403267280201,.01321790855972368,.013318661571308446,.013361935894975339,.014771481779768824,.02704724175762029,.036510848475591474,.0064768511393187575,.009166587278750178,.014048679667734017,.021082419398256124],[.015806251430550203,.014605764188198145,.013600689530260873,.015399651059856067,.016709284591431756,.02097482045448704,.03207414714941314,.04340548773646027,.007625817833503058,.010969817230498875,.017113367026003256,.026066583764784323]])

inc=act*dur/10000.

def thermal(name):
    local={'sym':[.375,.24375,.24375,.20625,.2625],
           'gpu':[.375,.3375,.15,.20625,.2625],
           'dla':[.375,.15,.3375,.20625,.2625]}[name]
    c=np.array([.05/r for r in local]+[.5,19.956375,56.39000850616202 if name=='sym' else 56.31102814499127])
    K=np.zeros((8,8))
    for a,b,r in [(i,5,r) for i,r in enumerate(local)]+[(5,6,.275),(6,7,.4006722054380664)]:
        K[a,a]+=1/r; K[b,b]+=1/r;K[a,b]-=1/r;K[b,a]-=1/r
    K[7,7]+=1/2.27047583081571
    return c,K

def make_jobs(rates,phase=.5,width=1000):
    a=[]
    for j,r in enumerate(rates):
        n=round(r*width/10000/2)
        assert abs(n-r*width/10000/2)<1e-9
        for kind in range(2):
            for k in range(n):
                rel=j*width+math.ceil((k+(phase if kind else 0))*width/n-1e-9)
                a.append([rel,kind,rel+350])
    a.sort()
    free=0; out=[]
    for rel,kind,dl in a:
        pre=max(rel,free);free=pre+3;out.append((rel,kind,dl,pre,free))
    return out,len(rates)*width+350

def base_energy(jobs,H,pair,entry):
    # 0.6 CPU, .3 PVA, .85 DRAM, and external .3; CPU pre/post activity fixed
    return (2.05+sum(idle[list(pair)]))*H/10000+len(jobs)*(.0003*1.3+.0002*.85)+sum(.0005*(.75+idle[entry[u]]-idle[pair[u]]) for u in range(2) if entry[u]!=pair[u])

def segments(jobs,H,pair,entry,plan):
    p=np.array([.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0])
    b=np.array([.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0])
    events={}
    def ev(t,u,dp,db=0):
        if t not in events:events[t]=np.zeros((2,8))
        events[t][:,u]+=[dp,db]
    def pulse(s,e,u,dp,db=0):ev(s,u,dp,db);ev(e,u,-dp,-db)
    for u,f in enumerate(pair):
        old=entry[u]
        if old!=f:
            pulse(0,5,u+1,.75)
            ev(5,u+1,idle[f]-idle[old],ib[f]-ib[old])
    for r,k,d,s,e in jobs:pulse(s,e,0,1.3)
    for i,u,f,s,e,_,_,_ in plan:
        k=jobs[i][1];pulse(s,e,u+1,act[k,f],bs[k,f]-ib[f]);pulse(e,e+2,0,.85)
    events.setdefault(H,np.zeros((2,8)))
    out=[];last=0
    for t,v in sorted(events.items()):
        if t>last:out.append((t-last,tuple(np.round(p,13)),tuple(np.round(b,13))))
        p+=v[0];b+=v[1];last=t
    return out

@lru_cache(None)
def matrices(model,p,b,dt):
    C,K=thermal(model);b=np.array(b);p=np.array(p)
    A=(-K+np.diag(b))/C[:,None];a=p/C
    M=np.zeros((10,10));M[:8,:8]=A;M[:8,8]=a;M[9,:8]=b;M[9,8]=p.sum()+.3
    return expm(M*(dt/10000)),A,a,np.linalg.solve(-A,np.ones(8))

obs=[0,1,2,3,4,6]

def steady_idle(model,entry):
    _,K=thermal(model);p=np.array([.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0]);b=np.array([.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0])
    return np.linalg.solve(K-np.diag(b),p)

def eval_plan(model,segs,T0,limit=80):
    z=np.r_[T0,1.,0.];peak=35+max(z[obs]);upper=peak;unc=0;bad=False
    def certify(z0,z1,p,b,dt):
        nonlocal peak,upper,unc,bad
        M,A,a,v=matrices(model,p,b,dt)
        lo=35+max(max(z0[obs]),max(z1[obs]))
        peak=max(peak,lo)
        if lo>limit+1e-8:bad=True;upper=max(upper,lo);return
        der=max(abs(A@z0[:8]+a)/v)
        hi=max(35+np.maximum(z0[obs],z1[obs])+v[obs]*der*(dt/10000)/2)
        if hi<=limit-1e-7:upper=max(upper,hi);return
        if dt<1/1024:unc+=1;upper=max(upper,hi);return
        mid=matrices(model,p,b,dt/2)[0]@z0
        certify(z0,mid,p,b,dt/2);certify(mid,z1,p,b,dt/2)
    for dt,p,b in segs:
        new=matrices(model,p,b,dt)[0]@z
        certify(z,new,p,b,dt)
        z=new
    return {'J':z[9],'peak_samples':peak,'upper':upper,'safe':not bad and unc==0,'end':z[:8],'unc':unc}

def cycle_state(model,segs,N,T0):
    M=np.eye(9)
    for dt,p,b in segs:M=matrices(model,p,b,dt)[0][:9,:9]@M
    ss=np.linalg.solve(np.eye(8)-M[:8,:8],M[:8,8])
    z=np.linalg.matrix_power(M,N)@np.r_[T0,1.]
    return ss,z[:8]

from collections import Counter

def compact_milp(jobs,H,pair,entry,seconds=.75):
    n=len(jobs);grid=5;M=math.ceil(H/grid)+2
    rr=[];cc=[];vv=[];lo=[];hi=[]
    lb=[];ub=[];obj=[]
    def variable(a,b,c=0):
        ix=len(lb);lb.append(a);ub.append(b);obj.append(c);return ix
    def row(terms,l=-np.inf,h=np.inf):
        idx=len(lo);lo.append(l);hi.append(h)
        for v,k in terms.items():
            if k:rr.append(idx);cc.append(v);vv.append(k)
    def constraint_sum(terms,l=-np.inf,h=np.inf):
        d={}
        for ix,c in terms:d[ix]=d.get(ix,0)+c
        row(d,l,h)
    s=[];x=[];low=[];up=[];dd=[];post_l=[];post_r=[];cost=[]
    for i,(r,k,d,pre,ready) in enumerate(jobs):
        a=[math.ceil(max(ready,5 if entry[u]!=f else 0)/grid) for u,f in enumerate(pair)]
        b=[math.floor((d-int(dur[k,f])-2)/grid) for f in pair]
        if all(l>h for l,h in zip(a,b)):return None,'no_route'
        fixed=0 if a[1]>b[1] else 1 if a[0]>b[0] else None
        x.append(variable(0 if fixed is None else fixed,1 if fixed is None else fixed,inc[k,pair[1]]-inc[k,pair[0]]))
        s.append(variable(min(a),max(b)))
        row({s[-1]:1,x[-1]:-(a[1]-a[0])},l=a[0])
        row({s[-1]:1,x[-1]:-(b[1]-b[0])},h=b[0])
        low.append(min(a));up.append(max(b));dd.append([math.ceil(dur[k,f]/grid) for f in pair])
        post_l.append([math.floor(dur[k,f]/grid) for f in pair])
        post_r.append([math.ceil((dur[k,f]+2)/grid) for f in pair])
        cost.append(inc[k,pair[0]])
    base=base_energy(jobs,H,pair,entry)
    cap=45/(.275+.4006722054380664+2.27047583081571)*H/10000-(base-.3*H/10000)-sum(cost)
    row({x[i]:obj[x[i]] for i in range(n)},h=cap)
    for i in range(n):
        for j in range(i+1,n):
            # main resource order disjunctions (same order variable for either common device)
            if up[i]+max(dd[i])>low[j] and up[j]+max(dd[j])>low[i]:
                y=variable(0,1)
                # y=1 means i before j. relax GPU if either assigned DLA.
                row({s[i]:1,s[j]:-1,y:M,x[i]:-M,x[j]:-M},h=M-dd[i][0])
                row({s[j]:1,s[i]:-1,y:-M,x[i]:-M,x[j]:-M},h=-dd[j][0])
                # relax DLA if either assigned GPU
                row({s[i]:1,s[j]:-1,y:M,x[i]:M,x[j]:M},h=3*M-dd[i][1])
                row({s[j]:1,s[i]:-1,y:-M,x[i]:M,x[j]:M},h=2*M-dd[j][1])
            # main intervals may be nonoverlapping irrespective of assignment => no constraints needed.
            if up[i]+max(post_r[i])<=low[j]+min(post_l[j]) or up[j]+max(post_r[j])<=low[i]+min(post_l[i]):continue
            z=variable(0,1)
            row({s[i]:1,s[j]:-1,x[i]:post_r[i][1]-post_r[i][0],x[j]:-(post_l[j][1]-post_l[j][0]),z:M},h=M+post_l[j][0]-post_r[i][0])
            row({s[j]:1,s[i]:-1,x[j]:post_r[j][1]-post_r[j][0],x[i]:-(post_l[i][1]-post_l[i][0]),z:-M},h=post_l[i][0]-post_r[j][0])
    # for pairs in nonoverlap condition above, main resource safe independent of assignment.
    A=coo_matrix((vv,(rr,cc)),shape=(len(lo),len(lb))).tocsc()
    res=milp(obj,integrality=np.ones(len(lb)),bounds=Bounds(lb,ub),constraints=LinearConstraint(A,lo,hi),options={'time_limit':seconds,'mip_rel_gap':0})
    if res.x is None:return None,str(res.status)
    plan=[];used=[set(),set(),set()]
    for i,job in enumerate(jobs):
        u=int(round(res.x[x[i]]));f=pair[u];st=int(round(res.x[s[i]]))*grid;k=job[1];e=st+int(dur[k,f])
        us=tuple(range(st//grid,math.ceil(e/grid)));ps=tuple(range(e//grid,math.ceil((e+2)/grid)))
        assert st>=max(job[4],5 if entry[u]!=f else 0) and e+2<=job[2]
        assert not used[u].intersection(us) and not used[2].intersection(ps)
        used[u].update(us);used[2].update(ps);plan.append((i,u,f,st,e,us,ps,float(inc[k,f])))
    assert sum(c[7] for c in plan)+base-.3*H/10000<=45/(.275+.4006722054380664+2.27047583081571)*H/10000+1e-7
    return plan,'opt' if res.status==0 else 'incumbent'

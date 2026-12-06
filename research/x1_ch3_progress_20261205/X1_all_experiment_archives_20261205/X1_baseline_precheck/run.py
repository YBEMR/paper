"""X1 preliminary fixed-OPP baseline adaptation, 2026-12-05.

NOT full CAuWS or Niknafs reproductions. Reconstructs the two-class candidate
profile from the conversation's prior numerical profile output. Independent
fixed CPU pre/post queues; 0.5-ms start grid and conservative occupancy bins,
immediate post after main; four preselected fixed GPU/DLA OPP pairs, no
within-flow frequency changes. Two 100-ms scenes, 35-ms deadline and final
35-ms tail. The hot history repeats a legal 235-ms schedule ~600 seconds.
The scalar heat budget is an adaptation of CAuWS Eq. (3), using common
Xavier B spread-to-ambient thermal resistance and 35 C reference energy.
Exact affine per-event replay includes thermal feedback and switching.
The regret heuristic uses shared scalar heat budget, not original dynamic TSP
or arrival prediction. The compact MILP uses the same discrete domain.
Solver status and wall-clock time may vary with environment.
Dependencies: NumPy, SciPy.
"""
import numpy as np, math, time, itertools
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix
from scipy.linalg import expm
from functools import lru_cache
# Reconstructed from displayed prior X1 parameter calculation, rows VGG19 and Inception-ResNet-v2.
dur=np.array([[99,86,81,73,69,66,62,60,323,265,219,191],[338,287,267,224,208,186,167,152,332,265,212,180]])
fg=np.array([522.75,624.75,675.75,828.75,905.25,1032.75,1198.5,1377.])
fd=np.array([550,750,1050,1395.2])
idle=np.r_[.3+.15*(fg-fg[0])/(fg[-1]-fg[0]),.125+.175*(fd-fd[0])/(fd[-1]-fd[0])]
ib=np.r_[.004+.004*(fg-fg[0])/(fg[-1]-fg[0]),.003+.003*(fd-fd[0])/(fd[-1]-fd[0])]
act=np.array([[3.1318610800967086,3.648284456612741,3.8867332691247736,4.663492848320482,5.214464293499987,6.4144711840188835,8.154023973768162,10.678949170420548,.752805998223091,1.1814810043868933,2.0079912130277027,3.2656375944091196],[3.2671660661963347,3.8787913094805173,4.199514336835499,5.338557196682765,6.076068572257458,7.845594689294953,10.589024644944331,14.35664241229705,1.0015796685591678,1.5719154145635499,2.671555723999435,4.344806267701067]])
bs=np.array([[.016670603702173326,.014371403267280201,.01321790855972368,.013318661571308446,.013361935894975339,.014771481779768824,.02704724175762029,.036510848475591474,.0064768511393187575,.009166587278750178,.014048679667734017,.021082419398256124],[.015806251430550203,.014605764188198145,.013600689530260873,.015399651059856067,.016709284591431756,.02097482045448704,.03207414714941314,.04340548773646027,.007625817833503058,.010969817230498875,.017113367026003256,.026066583764784323]])
inc=act*dur/10000.
# 8-node model from frozen JSON values retrieved earlier in this conversation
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
# fixed independent pre/post queues. Pre scheduled ASAP; post immediately after main, with conservatively exclusive 0.5ms bins.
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
def alternatives(jobs,H,pair,entry,grid=5):
    cols=[];res=[]
    for i,(r,k,d,pre,ready) in enumerate(jobs):
        ix=[]
        for u,f in enumerate(pair):
            earliest=max(ready,5 if entry[u]!=f else 0)
            for s in range(((earliest+grid-1)//grid)*grid,d-dur[k,f]-2+1,grid):
                e=s+int(dur[k,f]); postbins=range(e//grid,(e+2+grid-1)//grid)
                ix.append(len(cols));cols.append((i,u,f,s,e,tuple(range(s//grid,(e+grid-1)//grid)),tuple(postbins),float(inc[k,f])))
        res.append(ix)
    return cols,res
def base_energy(jobs,H,pair,entry):
    # 0.6 CPU, .3 PVA, .85 DRAM, and external .3; CPU pre/post activity fixed
    return (2.05+sum(idle[list(pair)]))*H/10000+len(jobs)*(.0003*1.3+.0002*.85)+sum(.0005*(.75+idle[entry[u]]-idle[pair[u]]) for u in range(2) if entry[u]!=pair[u])
def solve_pair(jobs,H,pair,entry,method,heatcap=45/(.275+.4006722054380664+2.27047583081571),seconds=.65):
    cols,ix=alternatives(jobs,H,pair,entry)
    if any(not x for x in ix):return None,'no_route',0
    base=base_energy(jobs,H,pair,entry)
    cap=heatcap*H/10000-(base-.3*H/10000)
    if cap<0:return None,'heat',0
    if method!='MILP':
        used=[set(),set(),set()];selected=[];remaining=list(range(len(jobs)));left=cap
        while remaining:
            poss={}
            for i in remaining:
                q=[c for c in ix[i] if cols[c][7]<=left+1e-10 and not used[cols[c][1]].intersection(cols[c][5]) and not used[2].intersection(cols[c][6])]
                if not q:return None,'no_slot',len(selected)
                q.sort(key=lambda c: (cols[c][7],cols[c][4],c))
                if method=='regret':
                    z=q[0]; alt=next((c for c in q if cols[c][1]!=cols[z][1]),None)
                    priority=float('inf') if alt is None else cols[alt][7]-cols[z][7]
                    poss[i]=(priority,z)
                else:
                    z=min(q,key=lambda c:(cols[c][4],cols[c][7],c)) if method=='EFT' else q[0]
                    poss[i]=(0,z)
            i=max(remaining,key=lambda i:(poss[i][0],-jobs[i][2],-i)) if method=='regret' else remaining[0]
            z=poss[i][1];c=cols[z]
            selected.append(z);used[c[1]].update(c[5]);used[2].update(c[6]);left-=c[7];remaining.remove(i)
        return [cols[c] for c in selected],'ok',len(selected)
    # time indexed binary choices, exact within conservative 0.5ms occupancy grid
    nb=math.ceil(H/5); rn=len(jobs)+3*nb+1
    rr=[];cc=[];vv=[]
    for z,c in enumerate(cols):
        i,u,f,s,e,ub,pb,cost=c
        ids=[i]+[len(jobs)+u*nb+x for x in ub]+[len(jobs)+2*nb+x for x in pb]
        rr.extend(ids+[rn-1]);cc.extend([z]*(len(ids)+1));vv.extend([1.]*len(ids)+[cost])
    A=coo_matrix((vv,(rr,cc)),shape=(rn,len(cols))).tocsc()
    upper=np.ones(rn);upper[-1]=cap
    lower=np.r_[np.ones(len(jobs)),np.full(rn-len(jobs),-np.inf)]
    obj=np.array([c[7] for c in cols])
    res=milp(obj,integrality=np.ones(len(cols)),bounds=Bounds(0,1),constraints=LinearConstraint(A,lower,upper),options={'time_limit':seconds,'mip_rel_gap':0})
    if res.x is None:return None,str(res.status),0
    sel=np.flatnonzero(res.x>.5)
    if len(sel)!=len(jobs):return None,'invalid',0
    return [cols[z] for z in sel],('opt' if res.status==0 else 'incumbent'),len(sel)
# quick one test
jobs,H=make_jobs([80,120])
for method in ['EFT','energy','regret','MILP']:
    t0=time.perf_counter()
    s,status,n=solve_pair(jobs,H,(4,11),(0,8),method)
    print(method,status,n, None if s is None else base_energy(jobs,H,(4,11),(0,8))+sum(c[7] for c in s),round(time.perf_counter()-t0,3))

# thermal events: affine temperature and full-system energy, T=35+theta.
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
# predeclared hot history: 140/s for two 100ms scenes and 35ms tail repeated; 119.15 requests/s effective.
hj,hH=make_jobs([140,140])
hp=(4,10)
hs,st,n=solve_pair(hj,hH,hp,hp,'EFT')
print('history',st,n,hH)
if hs is not None:
    hist={}
    for model in ['sym','gpu','dla']:
        hseg=segments(hj,hH,hp,hp,hs)
        initial=steady_idle(model,hp)
        ss,zh=cycle_state(model,hseg,round(600/(hH/10000)),initial)
        s=eval_plan(model,hseg,ss)
        print(model,'cycle safe',s['safe'],'peak upper',s['upper'],'sampled',s['peak_samples'],'init<=ss',np.all(initial<=ss+1e-8),'warm',zh.max()+35)
        if s['safe'] and np.all(initial<=ss+1e-8):hist[model]=zh

pairs=[(2,9),(4,10),(6,11),(7,11)]
hist_candidates=[]
for rate in [120,140]:
    hj,hH=make_jobs([rate,rate])
    for hp in pairs:
        hs,st,n=solve_pair(hj,hH,hp,hp,'EFT')
        if hs is None:continue
        hseg=segments(hj,hH,hp,hp,hs)
        allhist={}
        for model in ['sym','gpu','dla']:
            initial=steady_idle(model,hp)
            ss,zh=cycle_state(model,hseg,round(600/(hH/10000)),initial)
            result=eval_plan(model,hseg,ss)
            if result['safe'] and np.all(initial<=ss+1e-8):allhist[model]=zh
        print(rate,hp,len(allhist),{k:round(v.max()+35,3) for k,v in allhist.items()})
        if len(allhist)==3:hist_candidates.append((rate,hp,allhist,hs,hj,hH))
print("count",len(hist_candidates))

# use higher-heat safe 120/s history in existing fixed-pair set (effective 102.13/s with tails)
rate,hotpair,hist,hplan,hjobs,hH=hist_candidates[-1]
print('history chosen',rate,hotpair, 'effective',len(hjobs)/(hH/10000),'repetitions',round(600/(hH/10000)))
flows=[[80,120],[120,80],[120,140],[140,120],[140,160],[160,140]]
def run_batch(entry,history):
    results=[]
    for rates in flows:
        jobs,H=make_jobs(rates)
        for pair in pairs:
            for method in ['EFT','energy','regret','MILP']:
                start=time.perf_counter();plan,status,n=solve_pair(jobs,H,pair,entry,method,seconds=.5);elapsed=time.perf_counter()-start
                rec={'rates':rates,'pair':pair,'method':method,'status':status,'placed':n,'total':len(jobs),'sec':elapsed,'ref':None,'checks':{}}
                if plan is not None:
                    rec['ref']=base_energy(jobs,H,pair,entry)+sum(c[7] for c in plan)
                    seg=segments(jobs,H,pair,entry,plan)
                    # verify direct event ledger at reference temperature
                    assert abs(rec['ref']-sum(dt/10000*(sum(p)+.3) for dt,p,b in seg))<1e-9
                    rec['carry']=sum(jobs[c[0]][0]<1000 and c[4]+2>1000 for c in plan)
                    rec['slack']=min(jobs[c[0]][2]-c[4]-2 for c in plan)/10
                    for m in ['sym','gpu','dla']:
                        ini=steady_idle(m,entry) if history is None else history[m]
                        v=eval_plan(m,seg,ini)
                        rec['checks'][m]={k:v[k] for k in ('J','safe','peak_samples','upper','unc')}
                results.append(rec)
    return results
cold=run_batch((0,8),None)
from collections import Counter
print(Counter((r['method'],r['status']) for r in cold))

hot=run_batch(hotpair,hist)
print(Counter((r['method'],r['status']) for r in hot))
def summarize_group(rr):
    out={}
    for m in ['EFT','energy','regret','MILP']:
        rows=[x for x in rr if x['method']==m]
        out[m]={'complete':sum(x['ref'] is not None for x in rows),'safe':sum(all(v['safe'] for v in x['checks'].values()) for x in rows if x['checks']),'flow_coverage':sum(any(x['rates']==r and x['checks'] and all(v['safe'] for v in x['checks'].values()) for x in rows) for r in flows),'statuses':dict(Counter(x['status'] for x in rows))}
    return out
print('cold',summarize_group(cold))
print('hot',summarize_group(hot))
def bests(rr):
    for r in flows:
        print(r, {m:round(min((x['checks']['sym']['J'] for x in rr if x['method']==m and x['rates']==r and x['checks'] and x['checks']['sym']['safe']),default=float('nan')),6) for m in ['EFT','energy','regret','MILP']})
bests(cold);bests(hot)

# compact disjunctive MILP, equivalent conservative time-grid domain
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
# run and validate against previous proven optima
def compact_batch(entry,history,old):
    out=[]
    for rates in flows:
        jobs,H=make_jobs(rates)
        for pair in pairs:
            st=time.perf_counter();plan,status=compact_milp(jobs,H,pair,entry,seconds=.75);elapsed=time.perf_counter()-st
            rec={'rates':rates,'pair':pair,'method':'MILP-compact','status':status,'sec':elapsed,'ref':None,'checks':{}}
            if plan is not None:
                rec['ref']=base_energy(jobs,H,pair,entry)+sum(c[7] for c in plan)
                prev=next(x for x in old if x['method']=='MILP' and x['rates']==rates and x['pair']==pair)
                if prev['status']=='opt':assert abs(prev['ref']-rec['ref'])<1e-8 if status=='opt' else rec['ref']>=prev['ref']-1e-8
                seg=segments(jobs,H,pair,entry,plan)
                assert abs(rec['ref']-sum(dt/10000*(sum(p)+.3) for dt,p,b in seg))<1e-9
                rec['carry']=sum(jobs[c[0]][0]<1000 and c[4]+2>1000 for c in plan)
                rec['slack']=min(jobs[c[0]][2]-c[4]-2 for c in plan)/10
                for m in ['sym','gpu','dla']:
                    ini=steady_idle(m,entry) if history is None else history[m]
                    v=eval_plan(m,seg,ini)
                    rec['checks'][m]={k:v[k] for k in ('J','safe','peak_samples','upper','unc')}
            out.append(rec)
    return out
c2=compact_batch((0,8),None,cold)
print(Counter(x['status'] for x in c2),sum(x['sec'] for x in c2),sum(x['sec'] for x in cold if x['method']=='MILP'))

h2=compact_batch(hotpair,hist,hot)
print(Counter(x['status'] for x in h2),sum(x['sec'] for x in h2),sum(x['sec'] for x in hot if x['method']=='MILP'))
def comparison(heur,comp):
    out={}
    methods=['EFT','energy','regret','MILP-compact']
    for m in methods:
        rows=[x for x in heur+comp if x['method']==m]
        out[m]={'safe':sum(x['checks'] and all(v['safe'] for v in x['checks'].values()) for x in rows),
                'flow_coverage':sum(any(x['rates']==r and x['checks'] and all(v['safe'] for v in x['checks'].values()) for x in rows) for r in flows),
                'statuses':dict(Counter(x['status'] for x in rows))}
    return out
# corrected empty checks counting bool
def comparison(heur,comp):
    out={}
    for m in ['EFT','energy','regret','MILP-compact']:
        rows=[x for x in heur+comp if x['method']==m]
        out[m]={'safe':sum(bool(x['checks']) and all(v['safe'] for v in x['checks'].values()) for x in rows),
                'flow_coverage':sum(any(x['rates']==r and x['checks'] and all(v['safe'] for v in x['checks'].values()) for x in rows) for r in flows),
                'statuses':dict(Counter(x['status'] for x in rows))}
    return out
print(comparison(cold,c2),comparison(hot,h2))
gg=[]
for label,he,co in [('cold',cold,c2),('hot',hot,h2)]:
    for r in flows:
        for m in ['sym','gpu','dla']:
            def best(rows,method):
                return min((x['checks'][m]['J'] for x in rows if x['method']==method and x['rates']==r and x['checks'] and x['checks'][m]['safe']),default=np.nan)
            eft=best(he,'EFT'); energy=best(he,'energy'); regret=best(he,'regret'); mil=best(co,'MILP-compact')
            gg.append((label,r,m,eft,energy,regret,mil))
print('coverage',sum(np.isfinite(x[6]) for x in gg),len(gg))
for n,i,j in [('energy vs EFT',3,4),('regret vs energy',4,5),('MILP vs regret',5,6)]:
    x=[(row[i]-row[j])/row[i]*100 for row in gg if np.isfinite(row[i]) and np.isfinite(row[j])]
    print(n,len(x),np.mean(x),min(x),max(x),sum(v>1e-8 for v in x),sum(v<-1e-8 for v in x))
print("all successful compact:", [(x['rates'],x['pair'],x['status'],round(x['ref'],4)) for x in c2 if x['checks']])
print("unc",sum(v['unc'] for r in cold+hot+c2+h2 for v in r['checks'].values()),'max upper',max(v['upper'] for r in hot+h2 for v in r['checks'].values()),'cross',sum(x.get('carry',0)>0 for x in c2+h2), "all compact",sum(bool(x['checks']) for x in c2+h2))

# Export the four actually evaluated batches.
if __name__ == "__main__":
    import json
    from pathlib import Path
    def serial(o):
        if isinstance(o, np.generic): return o.item()
        if isinstance(o, np.ndarray): return o.tolist()
        raise TypeError(type(o).__name__)
    Path("reproduced_results.json").write_text(json.dumps(
        {"cold": cold, "hot": hot, "cold_compact": c2, "hot_compact": h2},
        default=serial, indent=2), encoding="utf-8")

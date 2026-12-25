from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import interleave as base
from interleave import *
from functools import partial
previous=base.variants
def modes2(j,ix,v):
    if len(v)==8 and v[4]==v[6] and v[5]==1:
        g,d,a,q,_,_,n,m=v
        ids=grid(m,q-1)
        pick=np.zeros(m,dtype=np.bool_);pick[ids]=True;pick[-1]=True
        y=np.full(len(j),g,dtype=np.int64);ii=j[:,1]==1
        y[ii]=np.where(pick[ix[ii]],d,g)
        return y
    return modes(j,ix,v)
def propose(pool,n,g,d,low,high,window,a):
    if a in names:return previous(pool,n,g,d,low,high,window,a)
    first,second=n
    if not pool or high[0]!=0 or not first or not second:
        return [base_recipe(q,n,g,d,p)for q in pool for p in local.PHASES]
    straight=a in ('edge','Ecut','Euniq','Eends','Eonly')
    full=a in ('both','cut','uniq','ends','only','flat','Eflat')
    cut=a in ('cut','Ecut','ends','Eends','flat','Eflat')
    mirror=a in ('ends','Eends','only','Eonly','flat','Eflat')
    def fits(count):
        return low[1]<=count<=high[1] and max(first*px.dur[0,g]+(second-count)*px.dur[1,g],count*px.dur[1,d])<=window
    left=(not straight)and fits(first)
    right=fits(first+1)
    out=[]
    for q in pool:
        y=q[1];v=base_recipe(q,n,g,d,(0,0));out.append(v)
        if y==0 or y==second:
            if cut:continue
        out.append(base_recipe(q,n,g,d,(0,1)))
        if q==pool[0]and right:out.append((g,d,0,first+1,first,1,*n))
        elif mirror:out.append((g,d,0,y,0,second-1,*n))
        else:out.append(base_recipe(q,n,g,d,(1,0)))
        if q==pool[0]and left:out.append(recipe_t(n,g,d,first))
        else:out.append(base_recipe(q,n,g,d,(1,1)))
    return out
def configure():
    install_source=inspect.getsource(base.gen).replace('local.retain(legal,False,3)',"""local.retain(legal,high[0]==0 and a in ('uniq','only','Euniq','Eonly'),3)""").replace('len(recipes)==4*len(pool)','len(recipes)<=4*len(pool)').replace('if v[4]!=n[0]:continue','if v[4]!=n[0]:continue')
    ns=dict(vars(base),modes=modes2,variants=propose)
    exec(compile(install_source,'edge_options','exec'),ns)
    base.gen=ns['gen'];base.setup()
    local.modes=modes2
    return base.gen
def check():
    gen1=configure()
    opts=['B','edge','both','cut','uniq','ends','only','Ecut','Euniq','Eends','Eonly']
    study.names=opts
    logs=[];db=[]
    for n in [(36,84),(66,54),(72,48),(60,60),(84,36),(78,42)]:
        for a in opts:
            cmenu=gen1(n,190,400,a,logs)
            if a in ('B','cut','ends','only'):print(n,a,len(cmenu),[u[:6]for u in cmenu if u[0]in (6,7)],flush=True)
    savecsv(OUT/'orientation.csv',logs)
    (D/'explore').mkdir(exist_ok=True)
    for t in seven:
        z=study.bundle(prev[t]);s.save(D/'explore'/(t+'.gz'),z)
        print(t,[(a,round(s.wl(v,'J'),4)if v['winner']else '-%d'%v['checks_bound'])for a,v in z.items()],flush=True)
if __name__=='__main__':check()

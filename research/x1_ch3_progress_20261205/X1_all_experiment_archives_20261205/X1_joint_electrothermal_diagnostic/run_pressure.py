from common import *
import common as cm,profile_x1 as px
from scipy.linalg import eigh
import statistics
from pathlib import Path
D=Path(__file__).resolve().parent
REG=json.loads((D/'protocol.json').read_text());S=json.loads((D/'study.json').read_text());menus={int(k):[tuple(q) for q in v] for k,v in json.loads((D/'menus.json').read_text()).items()};records=json.loads((D/'old_records.json').read_text());oldplans=json.loads((D/'old_plans.json').read_text());width=S['scene_ticks'];hp=np.array(old['pair'],dtype=np.int64)
original_matrices=px.matrices

def dump(n,x): (D/n).write_text(json.dumps(x,default=serial,separators=(',',':')))
def build_pool():
    groups=[];plans={}
    for rates in S['flows']:
        j,H=make_jobs(rates,S['phase'],width);j=np.array(j)
        for label,entry in [('cold',np.array([0,8])),('hot',hp)]:
            pool={};attempted=illegal=0
            def add(p,kind):
                validate(j,p,H,entry);key=hashlib.sha256(p.tobytes()).hexdigest()
                if key not in pool:pool[key]={'plan':p,'sources':set()}
                pool[key]['sources'].add(kind)
            for key,v in oldplans.items():
                if v['rates']==rates and v['entry']==entry.tolist():add(np.array(v['plan'],dtype=np.int64),'archived-final')
            recipes=set()
            for r in records:
                if r['rates']==rates and r['history']==label:
                    for arm in ('Energy4','Load4','Thermal4','WideRef'):recipes.update(tuple(map(tuple,q)) for q in r['methods'][arm]['terminal_recipes'])
            qs=[np.linspace(0,len(menus[r])-1,8).round().astype(int) for r in rates]
            extras=set(tuple(menus[r][qs[i][(k+offset*i)%8]] for i,r in enumerate(rates)) for k in range(8) for offset in (0,3))
            for q in sorted(recipes|extras):
                attempted+=1;p,ok=replay(j,assignment(j,q,width),H,entry)
                if ok:add(p,'archived-terminal' if q in recipes else 'rank-quantile')
                else:illegal+=1
            g={'rates':rates,'entry_label':label,'entry':entry.tolist(),'requests':len(j),'H':H,'attempted_recipes':attempted,'illegal_recipes':illegal,'pool':[]}
            for key,v in sorted(pool.items()):
                p=v['plan'];L=ledger(j,p,H,entry);sources=sorted(v['sources']);g['pool'].append(dict(id=key,ref_J=L[2],sources=sources,ledger=L,mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()));plans[key]=dict(rates=rates,entry=entry,plan=p,sources=sources)
            groups.append(g);print('POOL',rates,label,len(pool),'illegal recipes',illegal,flush=True)
    dump('pool_plans.json',plans);dump('pool_index.json',[{**g,'pool':[{k:v for k,v in p.items() if k!='ledger'} for p in g['pool']]} for g in groups]);return groups

def model(v):
    name,ta,re,rl,beta=v;C,_=thermal('sym');local=np.array([.375,.24375*rl,.24375*rl,.20625,.2625]);rsp=.275-2*.24375*(rl-1)/25;K=np.zeros((8,8))
    for a,b,r in [(i,5,r) for i,r in enumerate(local)]+[(5,6,rsp),(6,7,.4006722054380664*re)]:
        K[a,a]+=1/r;K[b,b]+=1/r;K[a,b]-=1/r;K[b,a]-=1/r
    K[7,7]+=1/(2.27047583081571*re);bm=beta*np.array([.004,np.max(bs[:,:8]),np.max(bs[:,8:]),0,0,0,0,0]);assert min(np.linalg.eigvalsh(K-np.diag(bm)))>0
    H=np.linalg.inv(K);assert rsp>0 and min(np.r_[idle-15*beta*ib,(act+idle-15*beta*bs).ravel()])>0 and .6-15*beta*.004>0
    return C,K,dict(name=name,Ta=ta,R_external=2.6711480362537747*re,local_GPU=float(local[1]),local_DLA=float(local[2]),R_spread_TTP=rsp,equal_power_mean=float(H[:5,:5].sum()/25),transfer_K_W=float(H[1,1]-H[1,2]),tau_max_s=float(1/min(np.linalg.eigvalsh(K/np.sqrt(C[:,None]*C[None,:])))),worst_feedback_min_eig=float(min(np.linalg.eigvalsh(K-np.diag(bm)))))

class Plant:
    def __init__(self,v):
        self.v=v;self.C,self.K,self.info=model(v);self.sq=np.sqrt(self.C);self.ambient=self.K@np.full(8,v[1]-35.);self.beta=v[-1];self.cache={};self.eig={}
    def mat(self,model,p,b,dt):
        key=(dt,p,b)
        if key not in self.cache:
            b0=np.asarray(b)*self.beta;p0=np.asarray(p);bk=tuple(b0)
            if bk not in self.eig:
                A=(-self.K+np.diag(b0))/self.C[:,None];lam,V=eigh((-self.K+np.diag(b0))/(self.sq[:,None]*self.sq[None,:]));vv=np.linalg.solve(-A,np.ones(8));assert max(lam)<0 and min(vv)>0;self.eig[bk]=A,lam,V,vv
            A,lam,V,vv=self.eig[bk];h=dt/10000.;d=(p0+self.ambient)/self.sq;rhs=(p0+self.ambient)/self.C;ex=np.exp(lam*h);h1=np.expm1(lam*h)/lam;h2=(h1-h)/lam;w=lam*h;ix=np.abs(w)<1e-4;h2[ix]=h*h*(.5+w[ix]/6+w[ix]**2/24+w[ix]**3/120)
            E=(V*ex)@V.T;H=(V*h1)@V.T;H2=(V*h2)@V.T;M=np.zeros((10,10));M[:8,:8]=E*self.sq[None,:]/self.sq[:,None];M[:8,8]=(H@d)/self.sq;M[8,8]=M[9,9]=1;M[9,:8]=((b0/self.sq)@H)*self.sq;M[9,8]=(p0.sum()+.3)*h+(b0/self.sq)@H2@d;self.cache[key]=M,A,rhs,vv
        return self.cache[key]
    def idle(self,entry):
        p=np.array([.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0]);b=self.beta*np.array([.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0]);return np.linalg.solve(self.K-np.diag(b),p+self.ambient)
    def eval(self,L,ini):
        # use archived exact affine event evaluator and interval envelope; install only this plant's matrix binding
        cm.matrices=self.mat;px.matrices=self.mat
        v,tr=cm.evaluate(self.v[0],L,ini);v['hot']=bool(v['peak']>80+1e-8);return v,tr[-1]
    def history(self,hj,p,H,N):
        L=ledger(hj,p,H,hp);P=L[1];M=np.eye(9)
        for dt,z in zip(np.diff(L[0]),P):M=self.mat(self.v[0],tuple(z[:8]),tuple(z[8:]),int(dt))[0][:9,:9]@M
        idle0=self.idle(hp);first=(M@np.r_[idle0,1])[:8];assert np.all(first>=idle0-1e-9)
        prev=np.linalg.matrix_power(M,N-1)@np.r_[idle0,1.];v,end=self.eval(L,prev[:8]);v.update(entry_peak=float(max(end[obs])+35),entry=end,cycles=N,duration_s=N*H/10000);return v

def summarize(rows):
    agg={}
    for name,*_ in REG['variants']:
        r=[x for x in rows if x['variant']==name];ok=[x for x in r if x['history_safe']];safe=[x for x in ok if x['safe_n']];mixed=[x for x in safe if x['hot_n']];change=[x for x in safe if x['min_full_hot']];g=[x['gain_pct'] for x in safe];cost=[x['thermal_cost_pct'] for x in change];agg[name]=dict(cells_total=len(r),history_valid=len(ok),with_safe=len(safe),mixed=len(mixed),pool_evals=sum(x['pool_n'] for x in ok),safe_candidates=sum(x['safe_n'] for x in ok),hot_candidates=sum(x['hot_n'] for x in ok),unresolved=sum(x['unc_n'] for x in ok),minimum_full_hot_with_safe=len(change),gain_cells=sum(x>1e-7 for x in g),gain_mean_pct=statistics.mean(g) if g else None,gain_max_pct=max(g) if g else None,safety_cost_max_pct=max(cost) if cost else None)
    return agg

def main():
    groups=build_pool();hj=np.array(old['history_jobs']);p=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:p[i]=[f,s,e]
    validate(hj,p,2350,hp);validate(hj,p,3500,hp);result=[];details=[];physics=[];histories={};checks=[]
    for v in REG['variants']:
        name=v[0];plant=Plant(v);physics.append(plant.info);hist={h:plant.history(hj,p,H,N) for h,H,N in [('moderate',3500,6000000//3500),('hot',2350,old['cycles'])]};hist['cold']=dict(safe=True,entry=plant.idle(np.array([0,8])),entry_peak=float(35+max(plant.idle(np.array([0,8]))[obs])));histories[name]=hist;print('VARIANT',name,'history',[(h,round(x['entry_peak'],4),x['safe'],round(x.get('peak',0),4)) for h,x in hist.items()],flush=True)
        if name=='Base':
            assert np.max(np.abs(hist['hot']['entry']+35-np.array(old['initial_state_C']['sym'])))<1e-6
            a=groups[0]['pool'][0]['ledger'];test,_=plant.eval(a,hist['cold']['entry']);cm.matrices=px.matrices=original_matrices;orig,_=cm.evaluate('sym',a,hist['cold']['entry']);assert abs(test['J']-orig['J'])<1e-7 and abs(test['peak']-orig['peak'])<1e-7;checks.append(dict(test=test,original=orig))
        for g in groups:
            for label in (['cold'] if g['entry_label']=='cold' else ['moderate','hot']):
                h=hist[label];r=dict(variant=name,rates=g['rates'],history=label,history_safe=h['safe'],pool_n=len(g['pool']),entry_peak=h['entry_peak'])
                if h['safe']:
                    arr=[]
                    for a in g['pool']:
                        vv,_=plant.eval(a['ledger'],h['entry']);rec={**vv,'id':a['id'],'ref_J':a['ref_J'],'mapping':a['mapping']};arr.append(rec);details.append(dict(variant=name,rates=g['rates'],history=label,**rec))
                    safe=[a for a in arr if a['safe']];b=min(arr,key=lambda x:(x['J'],x['id']));refmin=min(arr,key=lambda x:(x['ref_J'],x['id']));r.update(safe_n=len(safe),hot_n=sum(a['hot'] for a in arr),unc_n=sum(not a['hot'] and not a['safe'] for a in arr),min_full_hot=b['hot'],min_ref_hot=refmin['hot'],min_full=b,min_ref=refmin)
                    if safe:
                        e=min(safe,key=lambda a:(a['J'],a['id']));q=min(safe,key=lambda a:(a['ref_J'],a['id']));r.update(best_safe=e,reference_first_safe=q,gain_pct=100*(q['J']-e['J'])/q['J'],thermal_cost_pct=100*(e['J']-b['J'])/b['J'],map_changed=e['mapping']!=b['mapping'])
                result.append(r)
        print('DONE_VARIANT',name,summarize(result)[name],'matrices',len(plant.cache),flush=True);dump('results.json',result);dump('candidate_results.json',details);dump('physics.json',physics);dump('histories.json',histories);dump('checks.json',checks);dump('summary.json',summarize(result))
    print('DONE',len(result),len(details),flush=True)
if __name__=='__main__':main()

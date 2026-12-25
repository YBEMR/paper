"""Post hoc diagnostic on the sole 8-scene failure. No result goes back into the main solver."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import audit50 as audit
from mpf import *
from scoring import np,co
from monitor import load
def main8():
    launch(2);t='Q8_02';c=test[t]
    q=load(output('Scale',t));assert q['status']=='no_solution' and q['checks']==384 and q['raw']==q['tuned']==0
    co.trialcache.clear()
    plant,cl,ini,h,j,H=s.start(c)
    js=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(c['counts']))))
    ms=[experiment.menu(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],True,'E0')for n in c['counts']]
    md=[{p:recommended.assignment(z,x.release_index(z),p)for p in v}for v,z in zip(ms,js)]
    M=s.Layers(ms,md,j,H,cl,plant,ini,c)
    base=M.beam('R8',384)
    logs=[];first=None
    def auditplan(p,name,num):
        cm.validate(j,p,H,cl);L=cm.ledger(j,p,H,cl)
        v,tr=cm.evaluate(c['plant'],L,ini)
        if not v['safe']or v['unc']:return None
        z=dict(tag=t,arm=name,cert=dict(v,switches=L[3]),status='ok',winner=x.schedule_hash(p),jobs=x.schedule_hash(j),history=h,plan=p,rank=num)
        row=audit.verify(t,name,z);z['review']=row
        return z
    for width in [1024,4096,16384]:
        paths=M.beam('R8',width)
        assert paths[:384]==base
        for num,(_,path,_,_,_)in enumerate(paths,1):
            u=np.concatenate([d[m[i]]for i,m,d in zip(path,ms,md)])
            p,ok=cm.replay(j,u,H,cl)
            if ok:
                assert num>384
                if first is None:first=num
                ans=auditplan(p,'wider',num)
                if ans:break
        else:continue
        break
    else:
        import bound,witness
        seqs=bound.test(c)
        ans=witness.make(t,c,seqs);assert ans
        ans=auditplan(ans['plan'],'fastest',None)
    print('first timing-feasible rank',first,ans['arm'],ans['review'],flush=True)
    ans.update(first_timing=first,baseline_checked=384,width=width,local=len(M.trials))
    (P/'tables/witness8.json').write_text(json.dumps(ans,default=cm.serial,allow_nan=False,separators=(',',':'))+'\n')
if __name__=='__main__':main8()

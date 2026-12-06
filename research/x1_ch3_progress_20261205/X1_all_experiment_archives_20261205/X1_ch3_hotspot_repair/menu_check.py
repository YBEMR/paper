"""Evaluate the entire inherited uniform OPP recipe menu, no terminal top-K truncation."""
from repair import *
from common import replay,assignment,optimize
from retime import retime
import itertools

def main(name,label):
    v=next(x for x in json.load(open(D/'variants.json')) if x['name']==name);set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
    raw=json.load(open(D/'parent'/(name+'.json')));rec=next(x for x in raw['records'] if x['history']==label and x['rates']==[140,160]);menus=json.load(open(D/'parent'/(name+'_menus.json')));j,H=px.make_jobs(rec['rates'],.5,40000);j=np.array(j);ini=np.array(rec['entry']);records=[];plans={};cache={};t0=time.perf_counter()
    def cert(p,tag,meta=None):
        k=hashlib.sha256(p.tobytes()).hexdigest()
        if k not in cache:
            validate(j,p,H,hp);L=ledger(j,p,H,hp);r,tr=evaluate(name,L,ini);r.update(id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),hotnode=int(np.array(obs)[np.argmax(tr[:,obs].max(0))]),hot_tick=int(L[0][np.argmax(tr[:,obs].max(1))]));cache[k]=(r,tr,L,p);plans[k]=p
        a=cache[k];records.append(dict(a[0],tag=tag,recipe=meta));return a
    legal=0;attempt=0
    for q in itertools.product(*[menus[str(r)] for r in rec['rates']]):
        attempt+=1;p,ok=replay(j,assignment(j,q,40000),H,hp)
        if not ok:continue
        legal+=1;cert(p,'menu',q)
    seeds=list(cache.values());safes=sum(x[0]['safe'] for x in seeds);print(name,attempt,legal,len(seeds),safes,'min peak',min(x[0]['peak'] for x in seeds),flush=True)
    selected={};
    for metric in ['peak','J']:
        for x in sorted(seeds,key=lambda a:(a[0][metric],a[0]['id']))[:4]:selected[x[0]['id']]=x
    for ix,(r,tr,L,p) in enumerate(selected.values()):
        for tag,z in [('ordinary-dp',optimize(j,p,H,hp,L)),('thermal-dp',optimize(j,p,H,hp,L,tr*plant.beta))]:
            a=cert(z,tag);r2,tr2,L2,p2=a;cert(retime(j,p2,H,hp,L2,tr2*plant.beta),'thermal-retime')
        W,V,t=integrals(plant,L,tr,H,'peak');z=weighted_sweep(j,p,H,hp,W,V,(0,1));cert(z,'peak-retime')
    out=dict(variant=name,history=label,rates=rec['rates'],entry=ini.tolist(),attempts=attempt,legal=legal,menu_unique=len(seeds),menu_safe=safes,records=records,plans=plans,elapsed=time.perf_counter()-t0);(D/f'{name}_{label}_menu.json').write_text(json.dumps(out,default=serial,separators=(',',':'),allow_nan=False));print('DONE',name,len(cache),'min peak',min(a[0]['peak'] for a in cache.values()),'safe',sum(a[0]['safe'] for a in cache.values()),flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2])

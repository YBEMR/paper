from common import *
x=json.load(open('adapt_results.json'));p=json.load(open('adapt_plans.json'));rows=x['records'];n=0;d=[]
for a in rows:
 j,H=make_jobs(a['rates'],.5,40000);j=np.array(j);entry=(0,8) if a['history']=='cold' else tuple(old['pair'])
 for m,v in a['methods'].items():
  if not v['safe']:continue
  plan=np.array(p[v['id']]['plan'],dtype=np.int64);validate(j,plan,H,entry);L=ledger(j,plan,H,entry);assert hashlib.sha256(plan.tobytes()).hexdigest()==v['id'];assert abs(v['ref']-L[2])<1e-8;assert v['switches']==L[3];assert v['upper']<=80;n+=1
 a1=a['methods']['Proposed-pilot'];b=a['methods']['Prediction-inspired'];gain=100*(b['J']-a1['J'])/b['J'];v1=np.array(p[a1['id']]['plan']);v2=np.array(p[b['id']]['plan']);d.append((gain,a,{'refdiff':a1['ref']-b['ref'],'full_diff':a1['J']-b['J'],'mapping_diff':int(np.sum((v1[:,0]>=8)!=(v2[:,0]>=8))),'freq_diff':int(np.sum(v1[:,0]!=v2[:,0])),'time_diff':int(np.sum(v1[:,1]!=v2[:,1]))}))
a=min(d,key=lambda z:z[0])[1];j,H=make_jobs(a['rates'],.5,40000);j=np.array(j);entry=(0,8) if a['history']=='cold' else tuple(old['pair']);ini=steady_idle(a['model'],entry) if a['history']=='cold' else np.array(old['initial_state_C'][a['model']])-35;w={}
for name in ['Proposed-pilot','Prediction-inspired']:
 v=a['methods'][name];plan=np.array(p[v['id']]['plan']);L=ledger(j,plan,H,entry);ss=[(int(t),tuple(y[:8]),tuple(y[8:])) for t,y in zip(np.diff(L[0]),L[1])];z=eval_plan(a['model'],ss,ini);assert z['safe'] and abs(z['J']-v['J'])<1e-6;w[name]={'direct_J':z['J'],'upper':z['upper'],'reference_J':L[2],'switches':L[3]}
print('verified',n,'winner records','max loss witness',a['rates'],a['history'],a['model'],w)
write('verification.json',{'winner_records_validated':n,'prediction_pair_losses_mapping_changed':sum(z[2]['mapping_diff']>0 for z in d if z[0]<-1e-7),'prediction_pair_losses':sum(z[0]<-1e-7 for z in d),'max_loss_witness':{'rates':a['rates'],'history':a['history'],'model':a['model'],'arms':w},'pair_diffs':[dict(gain=z[0],rates=z[1]['rates'],history=z[1]['history'],model=z[1]['model'],**z[2]) for z in d]})

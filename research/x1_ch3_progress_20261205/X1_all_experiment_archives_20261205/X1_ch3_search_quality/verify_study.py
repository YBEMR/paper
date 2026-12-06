from benchmark import *
import statistics
S=json.loads((R/'study.json').read_text());records=json.loads((R/'records.json').read_text());plans=json.loads((R/'plans.json').read_text());assert len(records)==36
hp,hist,_,_,_,_=history();count=0;direct=[];mx=0.;mn=1e9;diff=0.;seen=set()
for row in records:
    j,H=make_jobs(row['rates'],S['phase'],S['scene_ticks']);j=np.array(j);entry=np.array((0,8) if row['history']=='cold' else hp);m=row['model'];ini=steady_idle(m,entry) if row['history']=='cold' else hist[m]
    for arm,v in row['methods'].items():
        if not v['safe']:continue
        o=plans[v['id']];assert o['rates']==row['rates'] and o['entry']==entry.tolist();p=np.array(o['plan'],dtype=np.int64);assert hashlib.sha256(p.tobytes()).hexdigest()==v['id'];L=check(j,p,H,entry);diff=max(diff,abs(L[2]-v['ref']));assert abs(L[2]-v['ref'])<1e-8;assert v['upper']<=80+1e-7;mx=max(mx,v['upper']);mn=min(mn,v['slack_ms']);count+=1
        # directly recompute all unique final plans for first model and all hot three-scene cases (plus globally max temperature below)
        key=(tuple(row['rates']),row['history'],m,v['id'])
        if key not in seen and (m=='sym' or (len(row['rates'])==3 and row['history']=='hot') or v['upper']>76.7):
            seg=[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(L[0]),L[1])];z=eval_plan(m,seg,ini);assert z['safe'] and abs(z['J']-v['J'])<1e-7*max(v['J'],1);direct.append(dict(id=v['id'],rates=row['rates'],history=row['history'],model=m,J=float(z['J']),delta_J=float(z['J']-v['J']),upper=float(z['upper'])));seen.add(key)
print('verified',count,'direct',len(direct),'max upper',mx,'min slack',mn,'ref discrepancy',diff,flush=True);write('verification.json',dict(checked=count,direct=direct,max_upper=mx,min_slack_ms=mn,max_ref_discrepancy=diff))
summary={'cases':len(records),'certifications':sum(r['unique_certificates'] for r in records),'methods':{k:sum(r['methods'][k]['safe'] for r in records) for k in records[0]['methods']},'pairs':{},'adaptive_triggered':sum(len(r['methods']['AdaptiveThermal']['expansions'])>1 for r in records),'max_upper':mx,'terminal_unsafe':sum(r['methods']['Thermal4']['terminal']-r['methods']['Thermal4']['seed_safe'] for r in records)}
for a,b in [('Thermal4','Load4'),('Thermal4','Energy4'),('WideRef','Thermal4'),('Map4','Map2')]:
    vals=[100*(r['methods'][b]['J']-r['methods'][a]['J'])/r['methods'][b]['J'] for r in records if r['methods'][a]['safe'] and r['methods'][b]['safe']];summary['pairs'][a+' vs '+b]=dict(n=len(vals),mean=statistics.mean(vals),min=min(vals),max=max(vals),win=sum(x>1e-7 for x in vals),tie=sum(abs(x)<=1e-7 for x in vals),loss=sum(x<-1e-7 for x in vals))
write('summary.json',summary);print(summary,flush=True)

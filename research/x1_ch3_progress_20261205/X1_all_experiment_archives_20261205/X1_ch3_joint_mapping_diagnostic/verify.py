"""Audit all saved candidates and selected witnesses by independent direct expm."""
from joint_plant import JointPlant,set_electrical,cm,px
from pathlib import Path
import numpy as np, json,hashlib,statistics
from scipy.linalg import expm
D=Path(__file__).resolve().parent
cfg=json.loads((D/'experiment.json').read_text());variants={v['name']:v for v in json.loads((D/'variants.json').read_text())};old=json.loads((D/'prior_history.json').read_text());hp=np.array(old['pair']);hj=np.array(old['history_jobs']);hplan=np.zeros((len(hj),3),np.int64)
for i,u,f,s,e,*rest in old['history_plan']:hplan[i]=[f,s,e]

def main():
    allrows=[];audits=[]
    for name in cfg['variants']:
        path=D/'out'/name
        if not (path/'records.json').exists():continue
        records=json.loads((path/'records.json').read_text());plans=json.loads((path/'plans.json').read_text());hist=json.loads((path/'histories.json').read_text());v=variants[name];set_electrical(v);plant=JointPlant(v);allrows.extend(records)
        checked=0;max_ref=0;seen={};echeck=[];hcheck=[]
        def direct(L,ini):
            z=np.r_[ini,1.,0.];pk=35+max(z[px.obs]);tt,P,*_=L
            for dt,row in zip(np.diff(tt),P):
                key=(int(dt),*row)
                if key not in seen:
                    p=row[:8];b=row[8:]*v['beta_factor'];M=np.zeros((10,10));M[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];M[:8,8]=p/plant.C;M[9,:8]=b;M[9,8]=p.sum()+.3;seen[key]=expm(M*(dt/10000))
                z=seen[key]@z;pk=max(pk,35+max(z[px.obs]))
            return z,pk
        for label,period in cfg['histories']:
            if period is None:continue
            L=cm.ledger(hj,hplan,period,hp);M=np.eye(9)
            for dt,row in zip(np.diff(L[0]),L[1]):
                p=row[:8];b=row[8:]*v['beta_factor'];A=np.zeros((9,9));A[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];A[:8,8]=p/plant.C;M=expm(A*(dt/10000))@M
            x=np.linalg.matrix_power(M,6000000//period)@np.r_[plant.idle(hp),1.];err=float(max(abs(x[:8]-np.array(hist[label]['entry']))));assert err<1e-6;hcheck.append(dict(history=label,max_entry_error=err))
        valid=[r for r in records if r['history_safe']]
        # independently integrate strongest positive/negative differences, all failure cells, max safe-temperature case
        selection={}
        for a,b in [('Thermal4','Energy4'),('Thermal4','Load4'),('Lookahead2','Select2')]:
            q=[(100*(r['methods'][b]['J']-r['methods'][a]['J'])/r['methods'][b]['J'],r) for r in valid if r['methods'][a]['safe'] and r['methods'][b]['safe']]
            if not q:continue
            for _,r in (max(q,key=lambda x:x[0]),min(q,key=lambda x:x[0])):
                for m in (a,b):
                    z=r['methods'][m];selection[(tuple(r['rates']),r['history'],z['id'])]=(r,z)
        for r in valid:
            if not r['expanded']['safe'] and r['expanded']['min_full'] is not None:
                a=r['expanded']['min_full'];selection[(tuple(r['rates']),r['history'],a['id'])]=(r,a)
        if valid:
            q=[(z['upper'],r,z) for r in valid for z in r['methods'].values() if z['safe']]
            if q:
                _,r,z=max(q,key=lambda a:a[0]);selection[(tuple(r['rates']),r['history'],z['id'])]=(r,z)
        for r in valid:
            j,H=px.make_jobs(r['rates'],cfg['phase'],cfg['scene_ticks']);j=np.array(j);entry=np.array([0,8] if r['history']=='cold' else hp)
            assert len(r['candidates'])==r['certifications']
            cand={z['id']:z for z in r['candidates']}
            for z in r['candidates']:
                p=np.array(plans[z['id']]['plan'],np.int64);cm.validate(j,p,H,entry);assert hashlib.sha256(p.tobytes()).hexdigest()==z['id'];assert hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==z['mapping'];L=cm.ledger(j,p,H,entry);err=abs(L[2]-z['ref']);assert err<1e-8;max_ref=max(max_ref,err);assert not z['safe'] or z['upper']<=80+1e-7;checked+=1
                if (tuple(r['rates']),r['history'],z['id']) in selection:
                    end,pk=direct(L,np.array(hist[r['history']]['entry']));de=float(end[9]-z['J']);dt=float(pk-z['peak']);assert abs(de)<1e-7 and abs(dt)<1e-5;echeck.append(dict(rates=r['rates'],history=r['history'],id=z['id'],energy_error=de,endpoint_peak_error=dt))
            for m,z in r['methods'].items():
                if z['safe']:assert cand[z['id']]['safe'] and abs(cand[z['id']]['J']-z['J'])<1e-10
        a=dict(variant=name,rows=len(records),legal_rows=len(valid),checked=checked,max_ref_error=max_ref,independent_checks=echeck,history_checks=hcheck);audits.append(a);print('VERIFIED',name,len(records),checked,len(echeck),flush=True)
    (D/'verification.json').write_text(json.dumps(audits,indent=2))
    B=[r for r in allrows if r['history_safe']];out=dict(registered=len(cfg['variants'])*len(cfg['flows'])*len(cfg['histories']),recorded=len(allrows),invalid_history=len(allrows)-len(B),legal=len(B),certifications=sum(r['certifications'] for r in B),methods={m:sum(r['methods'][m]['safe'] for r in B) for m in B[0]['methods']},hot_recoveries=sum(r['hot_recoveries'] for r in B),terminal=sum(r['terminal']['n'] for r in B),terminal_hot=sum(r['terminal']['hot'] for r in B),expanded=sum(r['expanded']['n'] for r in B),expanded_hot=sum(r['expanded']['hot'] for r in B),constraint_cost_cells=sum(bool(r['expanded']['safe'] and not r['expanded']['min_full']['safe']) for r in B),mixed=sum(0<r['terminal']['safe']<r['terminal']['n'] for r in B),failed=[{k:r[k] for k in ('variant','rates','history','entry_peak')} for r in B if not r['expanded']['safe']],pairs={},mapping_change=sum(r['methods']['Lookahead2']['mapping']!=r['methods']['Select2']['mapping'] for r in B if r['methods']['Lookahead2']['safe'] and r['methods']['Select2']['safe']),independent_checks=sum(len(a['independent_checks']) for a in audits),max_safe_upper=max(z['upper'] for r in B for z in r['methods'].values() if z['safe']),history_checks=sum(len(a['history_checks']) for a in audits))
    for a,b in [('Thermal4','Energy4'),('Thermal4','Load4'),('Lookahead2','Select2')]:
        q=[(100*(r['methods'][b]['J']-r['methods'][a]['J'])/r['methods'][b]['J'],r) for r in B if r['methods'][a]['safe'] and r['methods'][b]['safe']];mn,r0=min(q,key=lambda x:x[0]);mx,r1=max(q,key=lambda x:x[0]);out['pairs'][a+' vs '+b]=dict(n=len(q),mean=statistics.mean(x for x,r in q),min=mn,max=mx,wins=sum(x>1e-7 for x,r in q),ties=sum(abs(x)<=1e-7 for x,r in q),losses=sum(x<-1e-7 for x,r in q),best_case={k:r1[k] for k in ('variant','rates','history')},worst_case={k:r0[k] for k in ('variant','rates','history')})
    (D/'summary.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2),flush=True)
if __name__=='__main__':main()

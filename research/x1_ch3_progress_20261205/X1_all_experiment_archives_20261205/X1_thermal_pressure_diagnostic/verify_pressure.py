from run_pressure import *
from scipy.linalg import expm
res=json.loads((D/'results.json').read_text());details=json.loads((D/'candidate_results.json').read_text());plans=json.loads((D/'pool_plans.json').read_text());hist=json.loads((D/'histories.json').read_text());variants={v[0]:v for v in REG['variants']};out=[]
# Each variant's largest safe gain pair and first confirmed-hot candidate if present.
for name,v in variants.items():
    rr=[r for r in res if r['variant']==name and r.get('safe_n',0)>0];r=max(rr,key=lambda x:x['gain_pct']);cases=[dict(variant=name,rates=r['rates'],history=r['history'],**r[k]) for k in ('best_safe','reference_first_safe')];hot=[x for x in details if x['variant']==name and x['hot']];cases+=hot[:1];C,K,_=model(v);cache={};forcing=K@np.full(8,v[1]-35.)
    for a in cases:
        info=plans[a['id']];j,H=make_jobs(a['rates'],S['phase'],width);j=np.array(j);p=np.array(info['plan'],dtype=np.int64);entry=np.array([0,8] if a['history']=='cold' else hp);validate(j,p,H,entry);assert hashlib.sha256(p.tobytes()).hexdigest()==a['id'];L=ledger(j,p,H,entry);z=np.r_[hist[name][a['history']]['entry'],1.,0.];pk=35+max(z[obs]);assert abs(L[2]-a['ref_J'])<1e-8
        for dt,row in zip(np.diff(L[0]),L[1]):
            key=(int(dt),*row)
            if key not in cache:
                pow0=row[:8];beta=row[8:]*v[-1];M=np.zeros((10,10));M[:8,:8]=(-K+np.diag(beta))/C[:,None];M[:8,8]=(pow0+forcing)/C;M[9,:8]=beta;M[9,8]=pow0.sum()+.3;cache[key]=expm(M*(dt/10000))
            z=cache[key]@z;pk=max(pk,35+max(z[obs]))
        de=float(z[9]-a['J']);dtp=float(pk-a['peak']);assert abs(de)<1e-7 and abs(dtp)<1e-6,(name,de,dtp);out.append(dict(variant=name,rates=a['rates'],history=a['history'],id=a['id'],J=float(z[9]),peak=float(pk),J_error=de,peak_error=dtp));print('VERIFY',name,a['history'],a['rates'],round(de,12),round(dtp,12),flush=True)
assert len(details)==3436 and len(res)==162 and len(plans)==226
index=json.loads((D/'pool_index.json').read_text());assert sum(len(g['pool']) for g in index)==294
for g in index:
    j,H=make_jobs(g['rates'],S['phase'],width);j=np.array(j);entry=np.array(g['entry']);assert H==g['H']
    for a in g['pool']:
        p=np.array(plans[a['id']]['plan'],dtype=np.int64);validate(j,p,H,entry);assert hashlib.sha256(p.tobytes()).hexdigest()==a['id'];assert abs(ledger(j,p,H,entry)[2]-a['ref_J'])<1e-8
assert len([r for r in res if r['history_safe']])==138
assert all(r['safe_n']+r['hot_n']+r['unc_n']==r['pool_n'] for r in res if r['history_safe'])
dump('verification.json',dict(pool_instances_checked=294,unique_plan_arrays=226,checked=len(out),max_abs_energy_error=max(abs(x['J_error']) for x in out),max_abs_endpoint_peak_error=max(abs(x['peak_error']) for x in out),records=out));print('DONE',len(out),flush=True)

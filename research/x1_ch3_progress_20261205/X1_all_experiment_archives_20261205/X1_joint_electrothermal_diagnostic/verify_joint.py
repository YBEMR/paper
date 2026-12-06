"""Independent augmented-exponential cross-check of selected critical endpoints, and parent regression."""
from run_joint import *
from collections import Counter

def verify(v):
    set_electrical(v);plant=JointPlant(v);data=json.loads((D/'per_variant'/f'{v["name"]}.json').read_text());rows=data['rows'];details=data['details'];hist=data['histories'];safe=[r for r in rows if r.get('safe_n',0)];assert len(rows)==30 and len(details)==sum(r['pool_n'] for r in rows if r['history_safe']);assert all(r['safe_n']+r['hot_n']+r['unc_n']==r['pool_n'] for r in rows if r['history_safe']);checks={}
    def direct(L,ini):
        z=np.r_[ini,1.,0.];pk=35+max(z[px.obs]);tt,P,*_=L
        for dt,row in zip(np.diff(tt),P):
            key=(int(dt),*row)
            if key not in checks:
                p=row[:8];b=row[8:]*v['beta_factor'];M=np.zeros((10,10));M[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];M[:8,8]=p/plant.C;M[9,:8]=b;M[9,8]=p.sum()+.3;checks[key]=expm(M*(dt/10000))
            z=checks[key]@z;pk=max(pk,35+max(z[px.obs]))
        return z,pk
    selected={}
    def add(r,key,why):
        a=r[key];selected[(tuple(r['rates']),r['history'],a['id'])]=(r,a,why)
    if safe:
        r=max(safe,key=lambda r:r['gain_pct']);add(r,'best_safe','max_gain');add(r,'reference_first_safe','max_gain')
    mapped=[r for r in safe if r['temp_ranking_map_changed'] and r['gain_pct']>1e-7]
    if mapped:
        r=max(mapped,key=lambda r:r['gain_pct']);add(r,'best_safe','map_change');add(r,'reference_first_safe','map_change')
    changed=[r for r in safe if r['min_full']['hot']]
    for r in changed:
        add(r,'min_full','constraint_cost');add(r,'best_safe','constraint_cost')
    if not changed:
        hot=[a for a in details if a['hot']];
        if hot:
            a=hot[0];selected[(tuple(a['rates']),a['history'],a['id'])]=(a,a,'hot')
    out=[]
    for (rates,label,ident),(r,a,why) in selected.items():
        j,H=px.make_jobs(rates,study['phase'],study['scene_ticks']);j=np.array(j);entry=np.array([0,8]) if label=='cold' else hp;p=np.array(arrays[ident]['plan'],dtype=np.int64);cm.validate(j,p,H,entry);assert hashlib.sha256(p.tobytes()).hexdigest()==ident;L=cm.ledger(j,p,H,entry);assert abs(L[2]-a['ref_J'])<1e-8
        z,pk=direct(L,hist[label]['entry']);de=float(z[9]-a['J']);dpk=float(pk-a['peak']);assert abs(de)<1e-7 and abs(dpk)<1e-5,(v['name'],ident,de,dpk);out.append(dict(variant=v['name'],rates=rates,history=label,id=ident,why=why,energy_error=de,endpoint_peak_error=dpk))
    # Independently reconstruct hottest *valid* inherited state (if any) from the full same history cycle.
    valid=[h for h in reg['histories'] if h['period'] and hist[h['label']]['safe']];hcheck=None
    if valid:
        h=valid[-1];label=h['label'];period=h['period'];L=cm.ledger(hj,hplan,period,hp);tt,P,*_=L;M=np.eye(9)
        for dt,row in zip(np.diff(tt),P):
            p=row[:8];b=row[8:]*v['beta_factor'];A=np.zeros((9,9));A[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];A[:8,8]=p/plant.C;M=expm(A*(dt/10000))@M
        end=np.linalg.matrix_power(M,6000000//period)@np.r_[plant.idle(hp),1.];err=float(np.max(np.abs(end[:8]-hist[label]['entry'])));assert err<1e-6;hcheck=dict(variant=v['name'],label=label,max_entry_error=err)
    print('VERIFY',v['name'],len(out),hcheck,flush=True);return dict(checks=out,history=hcheck)

def main():
    parent=json.loads((D/'parent_results.json').read_text());base=json.loads((D/'per_variant/P0-S-E0.json').read_text())['rows'];mp0={(tuple(r['rates']),r['history']):r for r in parent if r['variant']=='Base'};b=0
    for r in base:
        k=(tuple(r['rates']),r['history'])
        if k not in mp0:continue
        a=mp0[k];assert a['history_safe']==r['history_safe'] and a['safe_n']==r['safe_n'] and a['hot_n']==r['hot_n'];assert abs(a['best_safe']['J']-r['best_safe']['J'])<1e-7;assert a['best_safe']['id']==r['best_safe']['id'];b+=1
    assert b==18
    with mp.Pool(3) as pool: ver=pool.map(verify,variants)
    checks=[a for x in ver for a in x['checks']];hist=[x['history'] for x in ver if x['history']];write(D/'verification.json',dict(parent_cells_reproduced=b,witnesses=len(checks),histories_checked=len(hist),max_abs_energy_error=max(abs(a['energy_error']) for a in checks),max_abs_endpoint_peak_error=max(abs(a['endpoint_peak_error']) for a in checks),max_history_error=max(a['max_entry_error'] for a in hist),checks=checks,histories=hist));print('VERIFIED',len(checks),len(hist),flush=True)
if __name__=='__main__':main()

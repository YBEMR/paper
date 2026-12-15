"""No reclassification. Confirm the pinned Core, including every duplicated registration."""
from pathlib import Path
import sys,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *
def canonical(c):
    return dict(counts=c["counts"],deadline_ms=int(c["deadline_ms"]),tail_ms=int(c["tail_ms"]),
        scene_s=int(c["scene_s"]),plant=c["plant"],profile=c.get("profile"),entry_clock=c["entry_clock"],
        history_period=c["history_period"],ambient_C=float(c.get("ambient_C",35)),limit_C=float(c.get("limit_C",80)))
def old_sha(a):return digest(json.dumps(a,sort_keys=True,allow_nan=False).encode())
def pinned(p):
    # Local working copies may have pre-review CSVs. Use original repository paths in a clean checkout.
    f=CORE/p
    if CORE.parent!=ROOT.parent:f=ROOT/'work'/Path(p).name
    assert digest(f.read_bytes())==read(ROOT/'protocols/accepted_evidence.json')[p],p
    return f
def run():
    fixed()
    src=pinned('migration.csv');a=readcsv(src);assert len(a)==127
    tr={}
    for g in ['two','central','dla_high','dla_low']:
        f=pinned('results/trajectory_'+g+'.csv')
        for r in readcsv(f):
            if r['arm']=='Core':tr[r['tag']]=r
    fresh={}
    for stage in ['budget','extra','links','mapping','unified','nomination']:
        for d in obs(stage):
            if d['tag'] not in design['new_input']['screen']:
                r=d['runs']['C0']
                assert r['config']==dict(name='C0',kind='C0',checks=384,pool=128,seeds=20,picks=4,nom='potential',keep=1,linked=None,cover=False,cert_cap=24)
                v=(r['winner']or '',r['status'],energy(d,r),d['jobs_hash'],r.get('reference_equal',False))
                if d['tag'] in fresh:assert fresh[d['tag']][:4]==v[:4]
                fresh[d['tag']]=v
    db=cases();out=[];seen={}
    for r in a:
        t=r['tag'];c=db[t];u=r['full_input_hash'];w=r['core_hash'];b=r['status'];alias=r['evidence_tag']
        assert r['verified']=='True' and b==r['old_status'] and r['old_hash']==w
        assert canonical(c)==canonical(db[alias]) and old_sha([canonical(c),r['jobs_hash']])==u,t
        rec=seen.setdefault(u,(b,w,r['core_J'],t));assert rec[:2]==(b,w)
        wall=None;delta=None;phys=None;independent=None;hist=None
        if b=='safe':
            q=tr[t];phys=q['verdict'];independent=q['norm_upper_C'];hist=q['trace_sha256']
            assert q['full_input']==u and q['winner']==w and phys=='safe' and float(independent)<=float(r['limit_C'])-1.e-7
            assert abs(float(q['independent_J'])-float(r['core_J']))<1.e-6 and abs(float(rec[2])-float(r['core_J']))<1.e-6
        else:assert not w and not r['core_J']
        fact='pinned_only'
        if t in fresh:
            ww,ss,J,jh,original=fresh[t];assert (ww,ss,jh)==(w,b,r['jobs_hash']),t
            if w:
                delta=J-float(r['core_J']);assert abs(delta)<1.e-6
            fact='stock_and_instrumented' if original else 'instrumented_only'
        out.append(dict(row=r['row'],tag=t,panel=r['panel'],family=r['family'],classes=len(c['counts'][0]),
            method='unchanged Core C0',commit=design['fixed'],checks_cap=384,pool_cap=128,seed_cap=20,pick_cap=4,cert_cap=24,
            full_input_hash=u,jobs_hash=r['jobs_hash'],first_tag=rec[3],source=r['core_source'],evidence_tag=alias,
            adopted_status=b,adopted_winner=w,adopted_J=r['core_J'],event_C=r['event_peak_C'],sample_C=r['sample_C'],
            upper_C=r['core_upper_C'],limit_C=r['limit_C'],preserved=True,source_type='verified_reuse',
            historical_replay=phys,independent_upper_C=independent,trajectory_sha256=hist,current_crosscheck=fact,
            current_minus_pinned_J=delta,delta_vs_C0_pct=0 if w else None))
    assert len(seen)==115
    write('regression.csv',out)
    print(len(out),len(seen),collections.Counter(x['current_crosscheck'] for x in out),max(abs(x['current_minus_pinned_J'] or 0) for x in out))
    print(collections.Counter(z[0] for z in seen.values()))
if __name__=='__main__':run()

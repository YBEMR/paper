"""Fixed-pool joint electrothermal diagnostic. Source files copied unchanged from parent archive."""
from pathlib import Path
import json, hashlib, itertools, time, statistics, multiprocessing as mp
import numpy as np
from scipy.linalg import eigh, expm
import run_pressure as rp
import common as cm
import profile_x1 as px
D=Path(__file__).resolve().parent
reg=json.loads((D/'registration.json').read_text())
index=json.loads((D/'pool_index.json').read_text()); arrays=json.loads((D/'pool_plans.json').read_text())
study=json.loads((D/'study.json').read_text()); old=json.loads((D/'prior_history.json').read_text())
hp=np.array(old['pair'],dtype=np.int64); hj=np.array(old['history_jobs']); hplan=np.zeros((len(hj),3),np.int64)
for i,u,f,s,e,*rest in old['history_plan']: hplan[i]=[f,s,e]
act0=px.act.copy(); bs0=px.bs.copy()
variants=[]
for p,l,e in itertools.product(reg['design']['pressure'],reg['design']['local'],reg['design']['electrical']):
    variants.append(dict(name=p['id']+'-'+l['id']+'-'+e['id'],**{k:v for q in (p,l,e) for k,v in q.items() if k!='id'}))
def write(path,obj):
    path.write_text(json.dumps(obj,default=cm.serial,separators=(',',':'),allow_nan=False))
def set_electrical(v):
    px.act[:]=act0;px.bs[:]=bs0
    for i,k in enumerate(('VGG19_DLA_activity_factor','InceptionResNetV2_DLA_activity_factor')):
        s=v[k];px.act[i,8:]=act0[i,8:]*s;px.bs[i,8:]=px.ib[8:]+(bs0[i,8:]-px.ib[8:])*s
    px.inc[:]=px.act*px.dur/10000.
    assert np.all(px.act>0) and np.all(px.bs>px.ib[None,:])
class JointPlant(rp.Plant):
    def __init__(self,v):
        self.cfg=v;re=v['external_R_factor'];beta=v['beta_factor'];self.v=[v['name'],35,re,1,beta];self.C,_=px.thermal('sym');local=np.array([.375,.24375*v['gpu_factor'],.24375*v['dla_factor'],.20625,.2625]);rsp=.275-(local[1]+local[2]-2*.24375)/25;K=np.zeros((8,8))
        for a,b,r in [(i,5,r) for i,r in enumerate(local)]+[(5,6,rsp),(6,7,.4006722054380664*re)]:
            assert r>0;K[a,a]+=1/r;K[b,b]+=1/r;K[a,b]-=1/r;K[b,a]-=1/r
        K[7,7]+=1/(2.27047583081571*re);bm=beta*np.array([.004,max(px.bs[:,:8].max(),px.ib[:8].max()),max(px.bs[:,8:].max(),px.ib[8:].max()),0,0,0,0,0]);mineig=float(np.linalg.eigvalsh(K-np.diag(bm)).min());assert mineig>0
        assert min(np.r_[px.idle-15*beta*px.ib,(px.act+px.idle-15*beta*px.bs).ravel()])>0 and .6-15*beta*.004>0
        assert min((px.act-15*beta*(px.bs-px.ib)).ravel())>0
        H=np.linalg.inv(K);self.K=K;self.sq=np.sqrt(self.C);self.ambient=np.zeros(8);self.beta=beta;self.cache={};self.eig={}
        self.info={**v,'local_gpu_K_W':local[1],'local_dla_K_W':local[2],'R_spread_TTP':rsp,'mean_equal_K_W':H[:5,:5].sum()/25,'gpu_transfer_K_W':H[1,1]-H[1,2],'dla_transfer_K_W':H[2,2]-H[1,2],'slow_tau_s':1/np.linalg.eigvalsh(K/np.sqrt(self.C[:,None]*self.C[None,:])).min(),'min_feedback_eig':mineig,'high_DLA_to_GPU_active_energy_ratio':[(px.act[i,11]*px.dur[i,11])/(px.act[i,7]*px.dur[i,7]) for i in range(2)]}

def group_data(v):
    set_electrical(v);groups=[]
    for g in index:
        j,H=px.make_jobs(g['rates'],study['phase'],study['scene_ticks']);j=np.array(j);assert H==g['H'];entry=np.array(g['entry']);pool=[]
        for a in g['pool']:
            p=np.array(arrays[a['id']]['plan'],dtype=np.int64);cm.validate(j,p,H,entry);assert hashlib.sha256(p.tobytes()).hexdigest()==a['id'];L=cm.ledger(j,p,H,entry);assert a['mapping']==hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()
            if v['VGG19_DLA_activity_factor']==v['InceptionResNetV2_DLA_activity_factor']==1: assert abs(L[2]-a['ref_J'])<1e-8
            pool.append(dict(id=a['id'],mapping=a['mapping'],ref_J=L[2],ledger=L))
        groups.append(dict(rates=g['rates'],entry_label=g['entry_label'],entry=entry,pool=pool))
    assert sum(len(g['pool']) for g in groups)==294;return groups

def run_variant(v):
    t0=time.monotonic();groups=group_data(v);plant=JointPlant(v);hist={}
    for h in reg['histories']:
        label,period=h['label'],h['period']
        if period is None:
            ini=plant.idle(np.array([0,8]));hist[label]=dict(entry=ini,entry_peak=35+max(ini[px.obs]),safe=bool(35+max(ini[px.obs])<=80),duration_s=0)
        else:
            cm.validate(hj,hplan,period,hp);hist[label]=plant.history(hj,hplan,period,6000000//period)
    rows=[];details=[]
    for g in groups:
        for label in (['cold'] if g['entry_label']=='cold' else [h['label'] for h in reg['histories'] if h['period'] is not None]):
            h=hist[label];r=dict(variant=v['name'],rates=g['rates'],history=label,history_safe=h['safe'],entry_peak=h['entry_peak'],pool_n=len(g['pool']))
            if h['safe']:
                arr=[]
                for a in g['pool']:
                    vv,_=plant.eval(a['ledger'],h['entry']);rec={**vv,'id':a['id'],'ref_J':a['ref_J'],'mapping':a['mapping']};arr.append(rec);details.append(dict(variant=v['name'],rates=g['rates'],history=label,**rec))
                safe=[a for a in arr if a['safe']];b=min(arr,key=lambda x:(x['J'],x['id']));refmin=min(arr,key=lambda x:(x['ref_J'],x['id']));r.update(safe_n=len(safe),hot_n=sum(a['hot'] for a in arr),unc_n=sum(not a['hot'] and not a['safe'] for a in arr),min_full=b,min_ref=refmin)
                if safe:
                    e=min(safe,key=lambda a:(a['J'],a['id']));q=min(safe,key=lambda a:(a['ref_J'],a['id']));r.update(best_safe=e,reference_first_safe=q,gain_pct=100*(q['J']-e['J'])/q['J'],thermal_cost_pct=100*(e['J']-b['J'])/b['J'],thermal_constraint_map_changed=e['mapping']!=b['mapping'],temp_ranking_map_changed=e['mapping']!=q['mapping'])
            rows.append(r)
    saf=[r for r in rows if r.get('safe_n',0)];valid=[r for r in rows if r['history_safe']];mixed=[r for r in saf if r['hot_n']];changed=[r for r in saf if r['min_full']['hot']];gain=[r['gain_pct'] for r in saf]
    summary=dict(variant=v['name'],history_valid=len(valid),safe_cells=len(saf),mixed_cells=len(mixed),evaluations=sum(r['pool_n'] for r in valid),safe=sum(r['safe_n'] for r in valid),hot=sum(r['hot_n'] for r in valid),unc=sum(r['unc_n'] for r in valid),constraint_cost_cells=len(changed),constraint_mapping_change=sum(r['thermal_constraint_map_changed'] for r in changed),temperature_ranking_mapping_change=sum(r['temp_ranking_map_changed'] and r['gain_pct']>1e-7 for r in saf),gain_cells=sum(g>1e-7 for g in gain),mean_gain=statistics.mean(gain) if gain else None,max_gain=max(gain) if gain else None,max_thermal_cost=max((r['thermal_cost_pct'] for r in changed),default=None),wall_s=time.monotonic()-t0)
    write(D/'per_variant'/f'{v["name"]}.json',dict(physics=plant.info,histories=hist,rows=rows,details=details,summary=summary));print('DONE',summary,'history',[(k,round(h['entry_peak'],3),h['safe']) for k,h in hist.items()],flush=True);return summary

def main():
    (D/'per_variant').mkdir(exist_ok=True);write(D/'variants.json',variants)
    with mp.Pool(3) as pool: summaries=pool.map(run_variant,variants)
    write(D/'summary.json',summaries)
    print('ALL DONE',len(summaries),sum(s['evaluations'] for s in summaries),flush=True)
if __name__=='__main__':main()

"""Validate the paired observations, then summarize them. Stdlib only."""
import csv,json,gzip,lzma,os,hashlib,sys,math
from pathlib import Path
from collections import Counter,defaultdict
from statistics import fmean,median
here=Path(__file__).resolve().parent
out=Path(os.environ.get('TABLES',here/'tables'))
out.mkdir(parents=True,exist_ok=True)
archive=Path(os.environ.get('LOGDIR',here/'observations'))
R=Path(os.environ['LEAN_ROOT'])/'research'
ref=Path(os.environ.get('OLD_TABLES',R/'x1_ch3_exact_plus_slim_20261226/tables'))
source=R/'x1_ch3_exact_five_20261226/manifest.json'
def check(path,s):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==s,path
check(source,'cab0973ab81b977b5011860040b907109b8f1665f181abdcb3a9a40d48d12bc6')
check(ref/'calls2.csv.xz','0eef230a2c27dbc02a8e5d96b2480a8d9e79998ba06890e1bb1a450751f08247')
check(ref/'inputs2.csv','64e8f3e4ca9c59f8abe9478758908ce7164688bbfe13c11c0a0b2db8bc9d081a')
m=json.loads(source.read_bytes());L=m['layout'];H=m['thermal']
tags=sorted(set(x['tag']for x in L+H))
assert len(tags)==1850
inputs={r['tag']:r for r in csv.DictReader(open(ref/'inputs2.csv'))}
historical={(r['tag'],r['arm']):r for r in csv.DictReader(lzma.open(ref/'calls2.csv.xz','rt'))if r['arm'] in ('Lean','Lean2')}
arms='F1 F2 F3 F4 S1 S2 S3 S4 AF2 AS2 GS2 CS2'.split()
def write(name,records):
    with open(out/(name+'.csv'),'w',newline='') as f:
        w=csv.DictWriter(f,list(records[0]),lineterminator='\n');w.writeheader();w.writerows(records)
def read():
    if len(sys.argv)==2:
        path=Path(sys.argv[1])
        assert {p.stem for p in path.glob('*.gz')}==set(tags)
        archive.mkdir(parents=True,exist_ok=True)
        for i in range(0,len(tags),200):
            with lzma.open(archive/('batch%02d.jsonl.xz'%(i//200)),'wt',preset=4) as f:
                for t in tags[i:i+200]:
                    line=gzip.decompress((path/(t+'.gz')).read_bytes()).decode()
                    f.write('["'+t+'",'+line+']\n')
    for fn in sorted(archive.glob('batch*.jsonl.xz')):
        with lzma.open(fn,'rt') as f:
            for line in f:yield json.loads(line)
# Reconstruct expected visited prefix and accepted plans without importing the solver.
def expected(arm,base):
    cert=base['cert'];pairs=base['pairs']
    mode=arm[0] if len(arm)>2 else 'fixed'
    selective='S' in arm
    limit=4 if mode!='fixed' else int(arm[-1])
    seen=[];good=[];energies=[];used=0
    for pre,post in pairs[:limit]:
        used+=1
        seen.extend([post] if selective else [pre,post])
        energy=min((cert[h][1] for h in ([post] if selective else [pre,post]) if cert[h][0]),default=None)
        prev=min(good,default=None)
        energies.append(energy)
        if energy is not None:good.append(energy)
        if used<2:continue
        if mode=='A' and good:break
        if mode=='G' and prev is not None and energy is not None and max(0,prev-energy)<.005*prev:break
        if mode=='C' and len(good)>=2 and sorted(good)[1]-min(good)<=.005*min(good):break
    fallback=selective and not good and used>0
    if fallback:seen.extend(p for p,q in pairs[:used])
    winner=min((h for h in seen if cert[h][0]),key=lambda h:(cert[h][1],h),default=None)
    return used,set(seen),winner,fallback
data={};drift=[];selected=[];stage=[]
for t,obs in read():
    assert set(obs)==set(arms) and t not in data
    data[t]={}
    base=obs['F4'];inp=inputs[t]
    assert len(base['pairs'])<=4 and len(base['cert'])<=8
    mappings=[]
    for p,q in base['pairs']:
        assert base['cert'][p][-1]==base['cert'][q][-1]
        mappings.append(base['cert'][q][-1])
    assert len(mappings)==len(set(mappings))
    for a,r in obs.items():
        n,accept,w,fb=expected(a,base)
        assert r['pairs']==base['pairs'][:n] and r['winner']==w,(t,a)
        assert set(r['cert'])==accept and all(r['cert'][h]==base['cert'][h]for h in accept)
        assert r['checks']<=384 and r['cpu']>0 and r['wall']>0
        assert r.get('menu')==base.get('menu') and r.get('jobs',inp['jobs'])==inp['jobs']
        assert r['status']==('ok' if w else 'temperature' if n else base['status'])
        assert r['status'] in ('ok','temperature','proof','timing','empty')
        v=r['cert'][w] if w else None
        if w:assert v[0] and v[2]<=80 and v[3]<=80 and v[1]>0
        data[t][a]=dict(status=r['status'],cpu=1000*r['cpu'],wall=1000*r['wall'],n=n,cert=len(accept),
            fb=int(fb),checks=r['checks'],J=v[1] if v else None,w=w,ct=1000*r['ct'],dp=1000*r['dp'])
    for a,key in [('F4','Lean'),('F2','Lean2')]:
        r=data[t][a];v=historical[t,key]
        both=bool(r['w'] and v['winner'])
        assert obs[a].get('menu','')==v['menu_hash'] and int(v['checks'])==r['checks']
        drift.append(dict(tag=t,arm=a,status_change=int(r['status']!=v['status']),
            both=int(both),winner_change=int(both and r['w']!=v['winner']),
            mapping_change=int(both and base['cert'][r['w']][-1]!=v['mapping']),
            abs_pct=abs(r['J']/float(v['J'])-1)*100 if both else None))
    row={i:inp[i] for i in ('tag','classes','scenes','rate','deadline_ms','ambient')}
    for a in arms:
        r=data[t][a]
        row.update({a+'_status':r['status'],a+'_J':round(r['J'],9)if r['w']else None,a+'_cpu_ms':round(r['cpu'],5),a+'_maps':r['n'],a+'_eval':r['cert']})
    selected.append(row)
assert sorted(data)==tags
write('paired',selected)
hist=[]
for a in ['F4','F2']:
    sub=[r for r in drift if r['arm']==a]
    e=[r['abs_pct'] for r in sub if r['both']]
    peak=max((r['abs_pct'],r['tag']) for r in sub if r['both'])
    hist.append(dict(arm=a,n=len(sub),**{key:sum(r[key] for r in sub)for key in ('status_change','both','winner_change','mapping_change')},mean_abs_pct=fmean(e),max_abs_pct=peak[0],worst=peak[1]))
write('rerun',hist)
write('rerun_exceptions',[r for r in drift if r['status_change'] or r['mapping_change'] or (r['abs_pct']or 0)>.1] or [dict(tag='none')])
def rounded(x):return round(x,7) if isinstance(x,float) else x
def pct95(g):return sorted(g)[math.ceil(.95*len(g))-1]
def summarize(group,g,a):
    v=[data[t][a]for t in g];b=[data[t]['F4']for t in g]
    ok=sum(x['w'] is not None for x in v)
    pair=[(x['J'],y['J'],t)for t,x,y in zip(g,b,v)if x['w'] and y['w']]
    gap=[(j/i-1)*100 for i,j,_ in pair]
    assert min(gap,default=0)>=-1e-8
    cpu=fmean(x['cpu']for x in v);old=fmean(x['cpu']for x in b)
    q=dict(panel=group,arm=a,n=len(g),solved=ok,rate_pct=100*ok/len(g),missed=sum(x['w']is not None and y['w']is None for x,y in zip(b,v)),
        cpu_ms=cpu,cpu_saved_pct=100*(1-cpu/old),speedup=old/cpu,median_cpu_ms=median(x['cpu']for x in v),wall_ms=fmean(x['wall']for x in v),
        paired=len(pair),base_J=fmean(x[0]for x in pair) if pair else None,J=fmean(x[1]for x in pair)if pair else None,
        mean_gap_pct=fmean(gap)if gap else None,p95_gap_pct=pct95(gap) if gap else None,max_gap_pct=max(gap,default=None),
        gt1=sum(x>1 for x in gap),gt05=sum(x>.5 for x in gap),same_winner=sum(x['w'] is not None and x['w']==y['w']for x,y in zip(b,v)),
        mean_maps=fmean(x['n']for x in v),mean_evals=fmean(x['cert']for x in v),mean_checks=fmean(x['checks']for x in v),fallback=sum(x['fb']for x in v),
        cert_wall_ms=fmean(x['ct']for x in v),dp_wall_ms=fmean(x['dp']for x in v),
        **{'n'+str(i):sum(x['n']==i for x in v)for i in range(5)})
    return {key:rounded(x)for key,x in q.items()}
groups={'all':tags}
for axis in ('rate','deadline','scenes','temperature'):
    subset=[x for x in L if x['axis']==axis] if axis!='temperature' else H
    groups[axis]=[x['tag']for x in subset]
    for x in subset:
        name=axis+'_'+str(x.get('classes',2))+'_'+str(x['ambient']if axis=='temperature' else x['level'])
        groups.setdefault(name,[]).append(x['tag'])
for k in (2,4):groups['classes_'+str(k)]=[t for t in tags if inputs[t]['classes']==str(k)]
groups['common12']=[t for t in tags if all(r['w']for r in data[t].values())]
summary=[summarize(name,g,a) for name,g in groups.items()for a in arms]
write('summary',summary[:len(arms)]);write('panels',summary[len(arms):])
exceptions=[]
for t in tags:
    for a in arms:
        x=data[t]['F4'];y=data[t][a]
        if not x['w']:continue
        gap=100*(y['J']/x['J']-1)if y['w']else None
        if gap is None or gap>1:
            exceptions.append(dict(tag=t,arm=a,status=y['status'],base_J=x['J'],J=y['J'],gap_pct=gap,maps=y['n']))
write('exceptions',exceptions)
effects=[]
for f,s in [('F'+str(i),'S'+str(i))for i in range(1,5)]+[('AF2','AS2')]:
    v=[data[t][f]for t in tags];u=[data[t][s]for t in tags]
    effects.append(dict(full=f,selective=s,full_calls=sum(r['cert'] for r in v),sel_calls=sum(r['cert']for r in u),
        changed_status=sum(x['status']!=y['status'] for x,y in zip(v,u)),changed_winner=sum(x['w']!=y['w'] for x,y in zip(v,u)),
        cpu_ms_saved=fmean(x['cpu']-y['cpu']for x,y in zip(v,u)),
        cpu_saved_pct=100*(1-sum(x['cpu']for x in u)/sum(x['cpu']for x in v)),
        eval_wall_saved_pct=100*(1-sum(x['ct']for x in u)/sum(x['ct']for x in v))))
write('selective',effects)
print('PASS',len(data),len(data)*len(arms),len(groups['common12']))
# Ex-post deterministic dispatcher. Not another independent runtime.
for t in tags:data[t]['by_class']=data[t]['S4' if inputs[t]['classes']=='4' else 'AS2']
write('exploratory',[summarize(g,groups[g],'by_class')for g in ('all','classes_2','classes_4')])
# Do not infer adaptive behavior from only the averages.
records=[]
for t in tags:
    ref4=data[t]['F4'];short=data[t]['F2']
    if ref4['w'] and (not short['w']or short['J']/ref4['J']>1.01 or data[t]['F1']['w'] is None):
        rec=dict(tag=t)
        for a in ('F1','F2','F3','F4','AS2','GS2','CS2'):
            r=data[t][a]
            rec[a+'_J']=r['J'];rec[a+'_maps']=r['n']
        records.append(rec)
write('trajectory',records)

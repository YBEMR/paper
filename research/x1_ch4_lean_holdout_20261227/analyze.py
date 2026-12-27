"""Archive and independently check the DP sweep. Standard library only."""
from pathlib import Path
import json,os,lzma,csv,hashlib,gzip,sys,math
from statistics import fmean,median
from collections import Counter
root=Path(__file__).resolve().parent
manifest=root/'manifest.json'
import random
dest=Path(os.getenv('TABLES',root/'tables'))
dest.mkdir(parents=True,exist_ok=True)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(manifest)=='250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8'
m=json.loads(manifest.read_bytes())
tags=sorted({x['tag'] for x in m['layout']+m['thermal']})
assert len(tags)==1850
inputs=m['cases']
arms=['F4','AS2','Freq2']
assert m['arms']==arms and sorted(inputs)==tags
def archive_rows(folder):
    for p in sorted(folder.glob('batch*.jsonl.xz')):
        with lzma.open(p,'rt')as f:
            for line in f:yield json.loads(line)
def pack_or_read(folder,live):
    if live:
        files=Path(live)
        assert set(x.stem for x in files.glob('*.gz'))==set(tags)
        folder.mkdir(exist_ok=True,parents=True)
        for i in range(0,len(tags),150):
            with lzma.open(folder/('batch%02d.jsonl.xz'%(i//150)),'wt',preset=4)as f:
                for t in tags[i:i+150]:
                    row=gzip.decompress((files/(t+'.gz')).read_bytes()).decode()
                    f.write('["'+t+'",'+row+']\n')
    yield from archive_rows(folder)
def table(name,rows):
    with (dest/(name+'.csv')).open('w',newline='')as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def detail(t):
    c=inputs[t];counts=c['counts']
    return dict(tag=t,classes=len(counts[0]),scenes=len(counts),rate=sum(counts[0]),
                deadline_ms=c['deadline_ms'],ambient=c['ambient_C'])
def verify(t,obs):
    assert set(obs)==set(arms)
    b=obs['F4'];s=obs['AS2'];c=inputs[t]
    order=arms.copy()
    random.Random('Validation-Dec27:'+t).shuffle(order)
    assert list(obs)==order
    assert s['pairs']==b['pairs'][:len(s['pairs'])]
    assert len(b['pairs'])<=4
    assert len({b['cert'][p][-1] for p,h in b['pairs']})==len(b['pairs'])
    for a,x in obs.items():
        assert x.get('jobs')==b.get('jobs') and x.get('menu')==b.get('menu')
        pairs=x['pairs'];n=len(pairs);cert=x['cert'];w=x['winner']
        assert x['wall']>0 and x['cpu']>0 and 0<=x['checks']<=384
        assert [p for p,q in pairs]==[p for p,q in b['pairs'][:n]]
        assert all(cert[q][-1]==b['cert'][p][-1] for p,q in pairs)
        safe={q for p,q in pairs if cert[q][0]}
        if a!='F4':
            # Streaming AS2 must neither stop without a feasible plan nor
            # process another mapping after first reaching the stop condition.
            for i in range(2,n):assert not any(q in safe for p,q in pairs[:i])
            assert n==len(b['pairs']) or (n>=2 and safe)
        initial=a=='F4' or not safe
        assert set(cert)=={q for _,q in pairs}|({p for p,_ in pairs} if initial else set())
        assert all(z==b['cert'][h]for h,z in cert.items() if h in b['cert'])
        assert all(max(z[2:4])<=c['limit_C']==80 and z[1]>0 for z in cert.values()if z[0])
        assert w==min((h for h,z in cert.items()if z[0]),key=lambda h:(cert[h][1],h),default=None)
        assert x['status']==('ok' if w else 'temperature' if pairs else b['status'])
        if a=='Freq2':
            assert n<=len(x['slots'])<=2*n
            assert all(0<u<=d for _,d,u in x['slots'])
        else:assert not x['slots']
        x['J']=cert[w][1] if w else None
        x['maps']=n;x['calls']=len(cert);x['fallback']=int(a!='F4' and n>0 and initial)
        x['upper']=cert[w][3] if w else None
        x['slot_full']=sum(d for _,d,u in x['slots'])
        x['slot_used']=sum(u for _,d,u in x['slots'])
    return obs

def calc(group,g,a,ref='AS2'):
    cur=[data[t][a]for t in g];base_rows=[data[t][ref]for t in g]
    pairs=[(x['J'],b['J'],t) for x,b,t in zip(cur,base_rows,g) if x['J'] and b['J']]
    gap=sorted((100*(j/v-1),t) for j,v,t in pairs)
    q=[v for v,t in gap]
    def avg(rows,k):return fmean(r[k]for r in rows)
    def cut(k):
        den=avg(base_rows,k)
        return 100*(1-avg(cur,k)/den)if den else None
    n=len(g);solved=sum(bool(x['winner'])for x in cur)
    full=sum(x['slot_full']for x in cur)
    z=dict(panel=group,arm=a,ref=ref,n=n,solved=solved,rate_pct=100*solved/n,
       losses=sum(not x['J'] and bool(b['J'])for x,b in zip(cur,base_rows)),
       gains=sum(bool(x['J'])and not b['J']for x,b in zip(cur,base_rows)),
       paired=len(q),J=fmean(j for j,v,t in pairs) if q else None,ref_J=fmean(v for j,v,t in pairs)if q else None,
       gap_pct=fmean(q)if q else None,median_pct=median(q)if q else None,p95_pct=q[math.ceil(.95*len(q))-1]if q else None,
       max_pct=max(q,default=None),worst=gap[-1][1]if q and q[-1]>1e-8 else None,
       gt1=sum(v>1 for v in q),gt05=sum(v>.5 for v in q),better=sum(v< -1e-8 for v in q),
       same_plan=sum(x['winner']==y['winner'] and bool(x['winner'])for x,y in zip(cur,base_rows)),
       cpu_ms=1000*avg(cur,'cpu'),cpu_saved_pct=cut('cpu'),speedup=avg(base_rows,'cpu')/avg(cur,'cpu'),
       cpu_median_ms=1000*median(x['cpu']for x in cur),wall_ms=1000*avg(cur,'wall'),
       dp_wall_ms=1000*avg(cur,'dp'),dp_wall_saved_pct=cut('dp'),cert_wall_ms=1000*avg(cur,'ct'),
       states_cut_pct=100*(1-sum(x['slot_used']for x in cur)/full)if full else None,
       mappings=sum(x['maps']for x in cur),evals=sum(x['calls']for x in cur),fallback=sum(x['fallback']for x in cur))
    for status in ['proof','empty','timing','temperature']:
        z[status]=sum(x['status']==status for x in cur)
    assert solved+sum(z[k]for k in ['proof','empty','timing','temperature'])==n
    z['near80']=sum(bool(x['winner'])and x['upper']>=79.9 for x in cur)
    z['above2maps']=sum(x['maps']>2 for x in cur)
    z['same_mapping']=sum(x['cert'][x['winner']][-1]==y['cert'][y['winner']][-1] for x,y in zip(cur,base_rows)if x['winner']and y['winner'])
    return {k:round(v,8)if type(v)==float else v for k,v in z.items()}
def panels():
    g={'all':tags}
    for key in ['rate','deadline','scenes','ambient']:
        ls=[x for x in m['layout']if x['axis']==key]if key!='ambient' else m['thermal']
        g[key]=[x['tag']for x in ls]
        for x in ls:
            label='%s_%s_%s'%(key,x.get('classes',2),x['ambient']if key=='ambient'else x['level'])
            g.setdefault(label,[]).append(x['tag'])
    for k in (2,4):g['classes_'+str(k)]=[t for t in tags if len(inputs[t]['counts'][0])==k]
    g['common']=[t for t in tags if all(x['J']for x in data[t].values())]
    for d in (19,21,23,25,30,35):
        g['dl_'+str(d)]=[t for t in g['deadline']if inputs[t]['deadline_ms']==d]
    g['tight']=[t for t in g['deadline']if inputs[t]['deadline_ms']in m['tight_ms']]
    g['hot']=[t for t in g['ambient']if inputs[t]['ambient_C']==m['hot_C']]
    for k in (2,4):g['tight_'+str(k)]=[t for t in g['tight']if len(inputs[t]['counts'][0])==k]
    for r in (128,144,160):g['hot_'+str(r)]=[t for t in g['hot']if sum(inputs[t]['counts'][0])==r]
    assert len(g['tight'])==400 and len(g['hot'])==150
    assert all(len(s)==len(set(s)) for s in g.values())
    return g

def bootstrap(groups):
    # Each base pair (task class count, index) travels together across all conditions.
    out=[]
    for name in ('all','tight','hot'):
        ts=groups[name]
        for ref in ['F4','AS2']:
            blocks={}
            for t in ts:
                x,y=data[t]['Freq2'],data[t][ref]
                k=len(inputs[t]['counts'][0]);i=int(t[-2:])
                z=blocks.setdefault(k,{}).setdefault(i,[0.,0.,0.,0])
                z[0]+=x['cpu'];z[1]+=y['cpu']
                if x['J'] and y['J']:
                    z[2]+=100*(x['J']/y['J']-1);z[3]+=1
            rng=random.Random(2026122705)
            strata=[list(d.values())for d in blocks.values()]
            assert all(len(d)==50 for d in strata)
            sims=[]
            for _ in range(5000):
                chosen=[rec for pool in strata for rec in rng.choices(pool,k=len(pool))]
                u,v,s,n=map(sum,zip(*chosen))
                assert n>0
                sims.append((100*(1-u/v),s/n))
            for key,series in zip(['cpu_saved_pct','gap_pct'],zip(*sims)):
                ordered=sorted(series)
                out.append(dict(panel=name,arm='Freq2',ref=ref,metric=key,blocks=len(strata)*50,
                           estimate=calc(name,ts,'Freq2',ref)[key],lo=ordered[124],hi=ordered[4874]))
    table('bootstrap',out)

def run():
    records=Path(os.environ.get('LOGDIR',root/'observations'))
    for t,d in pack_or_read(records,sys.argv[1]if len(sys.argv)>1 else None):
        assert t not in data
        data[t]=verify(t,d)
    assert sorted(data)==tags
    g=panels()
    bootstrap(g)
    summary=[calc('all',tags,a,ref)for ref in ['F4','AS2']for a in arms]
    table('summary',summary)
    table('panels',[calc(name,gg,a,ref)for name,gg in g.items()if name!='all' for ref in ('F4','AS2')for a in arms])
    paired=[];changes=[];large=[]
    for t in tags:
        r=detail(t);b=data[t]['AS2'];f=data[t]['F4']
        for a in arms:
            z=data[t][a]
            r[a+'_status']=z['status']
            r[a+'_J']=round(z['J'],9) if z['J']else None
            r[a+'_cpu_ms']=round(1000*z['cpu'],5)
            r[a+'_maps']=z['maps']
            r[a+'_upper_C']=z['upper']
            r[a+'_best_tuned_peak_C']=min((z['cert'][h][2] for _,h in z['pairs']),default=None)
            r[a+'_fallback']=z['fallback']
            r[a+'_winner']=z['winner']
            if bool(b['winner'])!=bool(z['winner']):
                changes.append(dict(**detail(t),arm=a,AS2=b['status'],variant=z['status'],maps=z['maps'],base_J=b['J'],new_J=z['J'],
                  base_upper=b['upper'],new_upper=z['upper'],tuned_peaks='|'.join('%.8f'%z['cert'][h][2]for _,h in z['pairs'])))
            if z['J'] and b['J'] and f['J']:
                da=100*(z['J']/b['J']-1);df=100*(z['J']/f['J']-1)
                if max(da,df)>1:
                    large.append(dict(**detail(t),arm=a,F4_J=f['J'],AS2_J=b['J'],new_J=z['J'],vs_AS2_pct=da,vs_F4_pct=df))
        for base in ['F4','AS2']:
            p=data[t][base]['J'];q=data[t]['Freq2']['J']
            r['gap_vs_'+base+'_pct']=100*(q/p-1)if p and q else None
        paired.append(r)
    table('paired',paired)
    for k in ['tight','hot']:table(k,[r for r in paired if r['tag']in g[k]])
    table('feasibility',changes or [dict(tag='none')]);table('large_losses',large)
    print('PASS',len(data),len(data)*len(arms),'paired checks passed; all-method intersection',len(g['common']))
data={}
if __name__=='__main__':run()

"""Recompute tables with the standard library. No calls into the solver."""
from pathlib import Path
from collections import Counter
from statistics import mean,median
import csv,gzip,lzma,os,sys,json,math

P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import design as d
D=Path(os.getenv('WORK',P/'scratch')).resolve()
T=P/'tables'
T.mkdir(exist_ok=True)
EPS=1e-6

def read(path):
    with (lzma.open if path.suffix=='.xz' else open)(path,'rt',encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))

def write(name,rows):
    assert rows,name
    with (lzma.open if name.endswith('.xz') else open)(T/name,'wt',encoding='utf-8',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)

def relaxed(c):
    """Two-class FIFO-release relaxation. Drop thermal limits, switch time and
    post-processor conflicts. Keep earliest non-dominated device completion pairs.
    Ordered ready times and deadlines admit release order on each device by exchange.
    """
    assert c['scene_s']==1
    ev=sorted((10000*u+((2*i+k)*10000+2*n-1)//(2*n),k)
              for u,counts in enumerate(c['counts']) for k,n in enumerate(counts) for i in range(n))
    H=10000*len(c['counts'])+c['tail_ms']*10
    ready=0
    states={0:0}
    for step,(r,k) in enumerate(ev,1):
        ready=max(ready,r)+3
        end=min(r+10*c['deadline_ms'],H)-2
        g,n=((60,191),(152,180))[k]
        pool={}
        for a,b in states.items():
            for x,y in ((max(ready,a)+g,b),(a,max(ready,b)+n)):
                if max(x,y)<=end:pool[x]=min(pool.get(x,math.inf),y)
        states={};best=math.inf
        for x,y in sorted(pool.items()):
            if y<best:states[x]=y;best=y
        if not states:return 0,step
    return 1,len(ev)

def load():
    results={}
    for k,g,t,l,arms in d.read(P/'order.json'):
        q=json.loads(gzip.decompress((D/f'{g}-{t}-{l}.gz').read_bytes()))
        assert (q['group'],q['tag'],q['limit'])==(g,t,l)
        assert arms==list(q['arms']) and len(set(arms))==len(arms)
        assert set(q.pop('plans'))==set(q['cert'])
        assert (g,t,l) not in results
        results[g,t,l]=q
    return dict(sorted(results.items()))

def pool(r):
    return r.get('initial',[])+r.get('after',[])

def verify(data,inputs):
    old=d.F/'tables'
    prior={v['tag']:v for v in read(old/'records.csv.xz') if v['arm']=='Both'}
    prevpath={v['tag']:v for v in read(old/'pathdelta.csv')}
    oldrel={v['tag']:v for v in read(old/'relaxed.csv')}
    audit=read(T/'audit.csv.xz')
    idx={(r['tag'],int(r['limit']),r['plan']):r for r in audit}
    matched=set()
    rerun=0
    solvers=0
    for (g,t,l),q in data.items():
        arms=q['arms'];cert=q['cert'];b=arms['Both']
        assert set(cert)==set(k for a in arms.values() for k in pool(a))
        for h,z in cert.items():
            rec=idx[t,l,h];matched.add((t,l,h))
            assert rec['jobs']==b['jobs'] and int(rec['valid'])==int(z['safe'])
            assert abs(float(rec['J'])-z['J'])<1e-6
            if z['safe']:assert float(rec['upper'])<=l
        for a,v in arms.items():
            solvers+=1
            assert v['jobs']==b['jobs'] and 0<v['cpu'] and v['wall']<600
            assert v['raw']==len(v.get('initial',[])) and v['tuned']==len(v.get('after',[]))
            assert v['checks']<=384 and v['local']<=8*len(inputs[t]['counts'])
            h=min((h for h in pool(v) if cert[h]['safe']),key=lambda h:(cert[h]['J'],h),default=None)
            assert h==v['winner'] and bool(h)==(v['status']=='ok')
            if g=='heat':
                other=data[g,t,80]['arms'][a]
                assert all(v.get(k)==other.get(k) for k in ('jobs','initial','after','checks','menu_hash'))
                if l==80 and a in ('Two','Both'):
                    assert {k:z for k,z in v.items() if k not in ('wall','cpu')}=={
                        k:z for k,z in data['rules',t,80]['arms'][a].items() if k not in ('wall','cpu')}
        for a,base in [('Two','Both'),('DP2','Both'),('Simple2','Simple')]:
            if a not in arms:continue
            for stage in ['initial','after']:
                n=4 if a=='DP2' and stage=='initial' else 2
                assert arms[a].get(stage,[])==arms[base].get(stage,[])[:n]
        for a,base in [('ColdDP','Both'),('Cold','ColdRank')]:
            if a in arms:assert arms[a].get('initial')==arms[base].get('initial')
        if g=='rules':
            p=prior[t]
            assert (b['winner'] or '')==p['winner'] and (not p['jobs'] or b['jobs']==p['jobs'])
            for a,s in [('Both','Limit4'),('Two','Limit2')]:
                k=arms[a]['winner'];oldj=prevpath[t][s]
                assert bool(k)==bool(oldj) and (not k or abs(float(oldj)-cert[k]['J'])<1e-7)
            rerun+=1
    assert len(matched)==len(idx)==len(audit) and solvers==3750 and rerun==100
    rows=[]
    for t,c in sorted(inputs.items()):
        q=data['rules' if t.startswith('F') else 'new',t,80]
        b=q['arms']['Both']
        ok=step=None
        if len(c['counts'][0])==2:
            ok,step=relaxed(c)
            assert ok or all(not v['winner'] for v in q['arms'].values())
            if t in oldrel:
                assert (ok,step)==(int(oldrel[t]['relaxed_feasible']),int(oldrel[t]['last_step']))
        rows.append(dict(tag=t,counts=c['counts'],status=b['status'],weighted_proof=int('proof' in b),
                         relaxed_feasible=ok,last_step=step))
    write('coverage.csv',rows)
    print('PASS',solvers,'solves,',len(audit),'replays, max abs error J',max(float(z['error_J'])for z in audit))
    print('coverage',Counter((z['tag'].rsplit('_',1)[0],z['status'],z['relaxed_feasible']) for z in rows))

def pick(r,z,ids,key='J',gate=False):
    """Same pool with different selection policy. Gate assesses the first choice only."""
    best=min((h for h in ids if gate or z[h]['safe']),key=lambda h:(z[h][key],h),default=None)
    status=r['status']
    if best and z[best]['safe']:status='ok'
    elif ids:
        status='uncertain' if any(z[h]['unc'] for h in ([best] if gate else ids)) else 'temperature'
    return dict(status=status,winner=best if status=='ok' else None,attempt=best)

def derive(data):
    out={}
    for key,q in data.items():
        g,t,l=key
        z=q['cert'];a=q['arms'];b=a['Both']
        alls=dict(a)
        if 'Cold' in a:
            cold=a['Cold']
            alls['Gate']=pick(cold,z,pool(cold),'ref',True)
            alls['SafeRef']=pick(cold,z,pool(cold),'ref')
            alls['Before']=pick(b,z,b.get('initial',[]))
        if g=='heat':
            base=data[g,t,80]['arms']['Both']
            h=base['winner']
            alls['Fixed80']=pick(base,z,[h] if h else [],gate=True)
        group=t.rsplit('_',1)[0]
        rows={}
        for name,r in sorted(alls.items()):
            h=r['winner']
            v=z.get(h,{})
            cand=pool(r)
            rows[name]=dict(group=g,series=group,tag=t,cap_C=l,arm=name,
                source='solve' if name in a else 'derived',status=r['status'],J=v.get('J'),
                ref_J=v.get('ref'),peak_sample_C=v.get('peak'),cert_upper_C=v.get('upper'),sw=v.get('sw'),
                winner=h,mapping=v.get('mapping'),attempt=r.get('attempt'),attempt_peak_C=z.get(r.get('attempt'),{}).get('peak'),
                cpu_s=r.get('cpu'),wall_s=r.get('wall'),menu=r.get('menu'),checks=r.get('checks'),
                local=r.get('local'),raw=r.get('raw'),tuned=r.get('tuned'),
                certified=sum(z[h]['safe'] for h in set(cand)) if name in a else None)
        out[key]=rows
    return out

def classify(x):
    return (x>EPS)-(x<-EPS)

def avg(v):return mean(v) if v else None

def paired(label,rows,arm,ref='Both'):
    """Direction is always alternative minus reference. Costs relative to reference.
    ref_saving is energy saved by the reference relative to the alternative."""
    r=[(v[arm],v[ref]) for v in rows]
    ar,br=zip(*r)
    s=Counter(a['status']for a in ar)
    good=[(a,b)for a,b in r if a['J'] and b['J']]
    diff=[100*(a['J']/b['J']-1)for a,b in good]
    by=Counter(map(classify,diff))
    cpu=sum(a['cpu_s'] or 0 for a in ar)
    cpu_b=sum(b['cpu_s'] or 0 for b in br)
    x=dict(group=label,arm=arm,base=ref,n=len(rows),base_ok=sum(bool(b['J'])for b in br),
           ok=s['ok'],lost=sum(bool(b['J'])and not a['J'] for a,b in r),
           gained=sum(bool(a['J'])and not b['J']for a,b in r),paired=len(diff),
           proof=s['proof'],empty=s['empty'],timing=s['timing'],temperature=s['temperature'],uncertain=s['uncertain'],
           mean_extra_pct=avg(diff),median_extra_pct=median(diff) if diff else None,
           max_extra_pct=max(diff,default=None),min_extra_pct=min(diff,default=None),
           worst_tag=good[diff.index(max(diff))][0]['tag'] if by[1] else None,
           better=by[-1],equal=by[0],worse=by[1],over_01=sum(v>0.1 for v in diff),
           base_saving_pct=avg([100*(1-b['J']/a['J'])for a,b in good]),
           mean_extra_J=avg([a['J']-b['J'] for a,b in good]),
           mean_peak_delta_C=avg([a['peak_sample_C']-b['peak_sample_C']for a,b in good]),
           different_plan=sum(a['winner']!=b['winner']for a,b in good),
           different_map=sum(a['mapping']!=b['mapping']for a,b in good),
           cpu_s=cpu or None,base_cpu_s=cpu_b or None,
           cpu_saved_pct=100*(1-cpu/cpu_b) if cpu_b and cpu else None)
    assert sum(s[k] for k in ['ok','proof','empty','timing','temperature','uncertain'])==len(r)
    return x

def aggregate(out):
    allrows=[v for rows in out.values()for v in rows.values()]
    write('per_case.csv.xz',allrows)
    def subset(g,p='',l=80):return [rows for (gg,t,ll),rows in out.items() if gg==g and t.startswith(p) and ll==l]
    paths=[];rules=[];heat=[];deltas=[];miss=[]
    for label,rows in [('N_all',subset('new','N')),('L8',subset('new','L8')),('F_all',subset('rules'))]+[
        (t,subset('new',t))for t in sorted({t.rsplit('_',1)[0] for g,t,l in out if t.startswith('N')})]:
        for a in ['Two','DP2']:
            z=paired(label,rows,a)
            z['strict']=int(not z['lost'] and not z['worse'])
            z['efficiency']=int(not z['lost'] and z['mean_extra_pct']<=.05 and z['max_extra_pct']<=.5 and z['cpu_saved_pct']>=10)
            paths.append(z)
    for label,rows in [('F_all',subset('rules')),('F2_120_19',subset('rules','F2_120_19')),
                       ('F2_160_35',subset('rules','F2_160_35')),('N2_120_19',subset('new','N2_120_19'))]:
        for a in ('NoCount','NoTail','Regular','Keep2','Flat','NoLocal','Simple','Simple2'):
            if a in rows[0]:rules.append(paired(label,rows,a))
    for l in [74,76,78,80]:
        label=f'F2_160_35_{l}'
        rows=subset('heat','',l)
        for a in ['Two','ColdRank','ColdDP','Cold','Gate','SafeRef','Before','Fixed80']:
            heat.append(paired(label,rows,a))
        for a,b in [('Gate','SafeRef'),('SafeRef','Cold'),('Cold','ColdRank'),('Cold','ColdDP')]:
            heat.append(paired(label,rows,a,b))
    for label in ['N2_120_35','N4_120_35']:
        rows=subset('new',label)
        for a in ['ColdRank','ColdDP','Cold','Gate','SafeRef','Before']:
            heat.append(paired(label,rows,a))
        for a,b in [('Gate','SafeRef'),('SafeRef','Cold'),('Cold','ColdRank'),('Cold','ColdDP')]:
            heat.append(paired(label,rows,a,b))
    for (g,t,l),rows in out.items():
        b=rows['Both']
        def num(a):
            return None if not (b['J'] and rows[a]['J']) else 100*(rows[a]['J']/b['J']-1)
        if g!='heat':
            deltas.append(dict(tag=t,Both=b['J'],Two=rows['Two']['J'],DP2=rows['DP2']['J'],
                               two_pct=num('Two'),dp2_pct=num('DP2'),
                               paths=b['raw'],tuned=b['tuned'],Both_s=b['cpu_s'],
                               Two_s=rows['Two']['cpu_s'],DP2_s=rows['DP2']['cpu_s']))
        if g=='rules' or t.startswith('N2_120_19'):
            for a,r in rows.items():
                if bool(r['J'])!=bool(b['J']) or (num(a) and classify(num(a))):
                    miss.append(dict(tag=t,arm=a,Both=b['J'],J=r['J'],extra_pct=num(a),status=r['status'],
                                     menu_Both=b['menu'],menu=r['menu'],checks_Both=b['checks'],checks=r['checks']))
    write('paths.csv',paths)
    write('path_cases.csv',deltas)
    write('mechanisms.csv',rules)
    write('mechanism_changes.csv',miss)
    write('heat.csv',heat)

def diagnostic(data,out):
    entries=[]
    for (g,t,l),q in data.items():
        z=q['cert'];a=q['arms']
        if 'Cold' not in a:continue
        x=out[g,t,l]
        h=a['Both']['winner']
        b=a['Both']
        initial=b.get('initial',[])
        final=b.get('after',[])
        case=dict(tag=t,limit_C=l,past_peak=b['past'],inlet=b['inlet'],
                  timed=len(initial),initial_safe=sum(z[u]['safe']for u in initial),
                  tuned_safe=sum(z[u]['safe']for u in final),
                  safe_paths=sum(z[i]['safe'] or z[f]['safe'] for i,f in zip(initial,final)),
                  best_index=next((i for i,p in enumerate(zip(initial,final),1) if h in p),None),
                  choice='init' if h in initial else 'tuned' if h else None,
                  pool_repeat80=int(g=='heat' and pool(b)==pool(data[g,t,80]['arms']['Both'])) if g=='heat' else None)
        for arm in ['Both','Two','ColdRank','ColdDP','Cold','Before','Gate','SafeRef','Fixed80']:
            r=x.get(arm,{})
            case[arm+'_status']=r.get('status')
            case[arm+'_J']=r.get('J')
            case[arm+'_peak_sample_C']=r.get('peak_sample_C')
        case['gate_attempt_sample_C']=x['Gate']['attempt_peak_C']
        case['fixed_attempt_sample_C']=x.get('Fixed80',{}).get('attempt_peak_C')
        entries.append(case)
    write('heat_cases.csv',entries)

if __name__=='__main__':
    d.check()
    data=load()
    verify(data,d.read(P/'inputs.json'))
    out=derive(data)
    aggregate(out)
    diagnostic(data,out)

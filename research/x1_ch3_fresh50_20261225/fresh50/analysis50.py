"""Statistics are computed strictly within input, with common-sample and wall-limit sensitivity checks. Standard library."""
from pathlib import Path
import hashlib,json,random,math,csv,itertools,statistics as st,collections,sys,struct
from monitor import D,load,late
P=D.parent;T=P/'tables'
def read(p):return list(csv.DictReader(open(p,encoding='utf8')))
def save(name,rows):
    if not rows:return
    with (T/name).open('w',newline='',encoding='utf8')as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
main=json.load(open(P/'study/cases.json'));scale=json.load(open(P/'meta/scale.json'));heat=json.load(open(P/'meta/heat.json'))
mc=json.load(open(P/'meta/mechanism.json'));allc=main|scale|heat
base=['Zhou','Li','cauws','niknafs'];five=['Both']+base
seven=five+['Global','Exact']
names={'Both':'MixedPrefix','cauws':'CAuWS','niknafs':'Niknafs','Global':'Global','Exact':'Exact','Li':'Li','Zhou':'Zhou','CArepeat':'CAuWS-repeat'}
def sd(xs):return st.stdev(xs)if len(xs)>1 else None
def avg(xs):return st.mean(xs)if xs else None
def med(xs):return st.median(xs)if xs else None
def value(row):return (row.get('cert')or row.get('certificate')or {}).get('J')
def advance(row,c):
    if not row['winner']:return None
    if len(c['counts'])!=2:return None
    mid=sum(c['counts'][0])*c['scene_s'];edge=c['scene_s']*10000;ps=row['plan'];n=0
    for g in (0,1):
        prev=[p for i,p in enumerate(ps)if i<mid and (p[0]>=8)==g]
        post=[p for i,p in enumerate(ps)if i>=mid and (p[0]>=8)==g]
        if not post or not prev:continue
        q=min(post,key=lambda v:v[1]);p=max(prev,key=lambda v:v[2])
        if q[0]!=p[0]and q[1]-5<edge:n+=1
    return n
def compute(t,a,v):
    c=allc[t];J=value(v);cert=v.get('cert')or v.get('certificate')or {}
    assert bool(J)==bool(v['winner'])
    if J:
        assert cert['safe'] and not cert['unc'] and cert['upper']<=c['limit_C'] and cert['J']>0
        assert hashlib.sha256(b''.join(struct.pack('<qqq',*q)for q in v['plan'])).hexdigest()==v['winner']
        if a in base or a=='CAcheck':
            assert min((j['certificate']['J'],j['certificate']['hash'])for j in v['attempts']if j.get('certificate',{}).get('safe'))==(J,v['winner'])
    u=v.get('attempts',[])
    return dict(tag=t,arm=a,K=len(c['counts'][0]),r=sum(c['counts'][0]),D=c['deadline_ms'],n=len(c['counts']),seconds=c['scene_s'],ambient=c['ambient_C'],period=c['history_period'],limit=c['limit_C'],jobs=v.get('jobs')or v.get('jobs_hash'),N=c['scene_s']*sum(map(sum,c['counts'])),winner=v['winner'],status=v['status'],J=J,peak=cert.get('peak'),upper=cert.get('upper'),early=advance(v,c),cpu=v.get('cpu'),wall=v.get('wall'),checks=v.get('checks'),local=v.get('local'),tuned=v.get('tuned'),raw=v.get('raw'),
       attempts=len(u),sensitive=int(late(v)),limits=sum('limit'in str(a['why'])for a in u),incumbents=sum(z.get('stats',{}).get('nonoptimal_incumbents',0)for z in u),
       rejected=sum(a['why']=='invalid_device_or_switch'for a in u),inlet=(v.get('history')or {}).get('entry_peak'),prior_peak=(v.get('history')or {}).get('peak'))
def pct(x,y):return 100*(1-x/y)if x and y else None
def group_defs():
    g={'total':list(main)}
    for k in (2,4):
        g[f'K{k}']=[t for t in main if t[1]==str(k)]
        for r,d in [(80,35),(120,35),(160,35),(120,19),(120,25)]:
            nm=f'F{k}_{r}_{d}';g[nm]=[t for t in main if t.startswith(nm+'_')];assert len(g[nm])==50
    return g
groups=group_defs()
def compare(db,ts,a,b,title='total',scope='pair'):
    x=[(t,db[t,a]['J'],db[t,b]['J']) for t in ts]
    v=[(t,m,n,pct(m,n))for t,m,n in x if m and n]
    gains=[q[3]for q in v];imp=sum(z>1e-6 for z in gains);worse=sum(z< -1e-6 for z in gains)
    return dict(group=title,scope=scope,method=a,reference=b,n=len(ts),ok=sum(bool(m)for _,m,n in x),ref_ok=sum(bool(n)for _,m,n in x),only_method=sum(bool(m)and not n for _,m,n in x),only_ref=sum(bool(n)and not m for _,m,n in x),paired=len(v),mean=avg(gains),median=med(gains),pooled=pct(sum(r[1]for r in v),sum(r[2]for r in v)),stdev=sd(gains),better=imp,equal=len(v)-imp-worse,worse=worse,over_01=sum(z<-.1 for z in gains),best=max(gains,default=None),worst=min(gains,default=None),worst_case=min(v,key=lambda z:z[-1])[0]if v else None)
def loadall(final):
    rows={};attempts=[];data={}
    for a in seven+['Scale','CAcheck','Ablation']:
        for f in sorted((D/a).glob('*.gz')):
            t=f.stem;v=load(f)
            if a=='Ablation':
                for k,z in v.items():rows[t,k]=compute(t,k,z)
            else:
                rows[t,a]=compute(t,a,v)
                if t in mc and a=='Both':data[t]=v
                for i,u in enumerate(v.get('attempts',[])):
                    attempts.append(dict(tag=t,arm=a,num=i,setting=u.get('setting'),reason=u.get('why'),rho=u.get('rho'),adjust=u.get('adjust'),duration=u.get('s'),stats=u.get('stats'),J=u.get('certificate',{}).get('J')))
    for t in mc:
        if (t,'Replay')in rows and (t,'Both')in rows:
            u,z=rows[t,'Replay'],rows[t,'Both']
            assert u['winner']==z['winner'] and u['status']==z['status'],t
            if u['winner']:
                assert u['J']==z['J']
                assert abs(((data[t].get('initial')or {}).get('J')or 0)-(rows[t,'Before']['J']or 0))<1e-6
            assert (u['checks']or 0)==(z['checks']or 0) and (u['local']or 0)==(z['local']or 0)
    if final:
        assert all((t,a)in rows for t in main for a in seven)
        assert sum(a=='Replay'for t,a in rows)==150
        assert sum(a=='Scale'for t,a in rows)==350
        assert sum(a=='Both'for t,a in rows)==522
        assert set(t for t,a in rows if a=='CAcheck')==set(t for t in main if rows[t,'cauws']['sensitive'])==set(json.load(open(T/'late.json')))
        aud={(r['tag'],r['arm']):r for r in read(T/'audit.csv')}
        assert set(aud)==set(rows)
        for key,line in rows.items():
            assert aud[key]['winner']==(line['winner']or '')
            if line['J']:assert abs(float(aud[key]['J'])-line['J'])<1e-6
        for t in main:
            assert len(set(rows[t,a]['jobs']for a in seven if rows[t,a]['jobs']))==1
        save('records.csv',list(rows.values()));save('attempts.csv',attempts)
    return rows
def fixed(db,ts,methods):return [t for t in ts if all(db[t,a]['J']for a in methods)]
def macro(db,ts,g,ref,which='cauws'):
    meths=['Both','Zhou','Li',which,'niknafs']
    common=fixed(db,ts,meths);nonearly=[t for t in common if db[t,'Both']['early']==0]
    for a in ref:
        yield compare(db,ts,'Both',a,g,'pair')
        yield compare(db,common,'Both',a,g,'five')
        yield compare(db,nonearly,'Both',a,g,'five_no_advance')
def collate(db):
    pairs=[];counts=[];detail=[];internal=[];external=[];sens=[];lost=[]
    for t in main:db[t,'CArepeat']=db.get((t,'CAcheck'),db[t,'cauws'])
    for group,ts in groups.items():
        for m in seven+['CArepeat']:
            r=[db[t,m] for t in ts];z=[q for q in r if q['J']]
            counts.append(dict(group=group,arm=m,N=len(ts),ok=len(z),rate=100*len(z)/len(ts),mean_J=avg([q['J']for q in z]),avg_cpu=avg([q['cpu']for q in r if q['cpu']]),sensitive=sum(q['sensitive']for q in r),nonoptimal=sum(q['incumbents']for q in r),early=sum(bool(q['early'])for q in z),rejected=sum(q['rejected']for q in r)))
        pairs.extend(macro(db,ts,group,base))
        sens.extend(macro(db,ts,group,['Zhou','Li','CArepeat','niknafs'],'CArepeat'))
        for a in ['Global','Exact']:
            q=compare(db,ts,'Both',a,group)
            cold=[db[t,a]['cpu'] for t in ts];new=[db[t,'Both']['cpu']for t in ts]
            q.update(cpu_ref=sum(cold),cpu=sum(new),cpu_delta=100*(sum(new)/sum(cold)-1),cpu_med=med([100*(n/p-1)for n,p in zip(new,cold)]))
            internal.append(q)
    for t,v in main.items():
        mine=db[t,'Both'];heads=[b for b in base if db[t,b]['J']]
        en={a:db[t,a]['J'] for a in seven+['CArepeat']}
        stub=dict(tag=t,K=mine['K'],rate=mine['r'],deadline=mine['D'],id=int(t[-2:]),counts=v['counts'],**en,common=int(all(en[a]for a in five)),only_proposed=int(bool(mine['J'])and not heads),missed=int(not mine['J']and bool(heads)),proven=int(any(db[t,b]['status']in ('proof','proven_infeasible')for b in seven)),
          **{'vs_'+a:pct(en['Both'],en[a])for a in en if a!='Both'})
        detail.append(stub)
        if stub['missed'] or not mine['J'] or (en['Both']and not en['Global']) or (en['Both']and not en['Exact']):lost.append(stub)
    rts=[t for t in main if (t,'CAcheck')in db]
    save('recheck.csv',[dict(tag=t,initial=db[t,'cauws']['J'],repeat=db[t,'CAcheck']['J'],old_status=db[t,'cauws']['status'],new_status=db[t,'CAcheck']['status'],initial_nonoptimal=db[t,'cauws']['incumbents'],repeat_nonoptimal=db[t,'CAcheck']['incumbents'])for t in rts])
    save('coverage.csv',counts);save('comparison.csv',pairs);save('sensitivity.csv',sens);save('internal.csv',internal);save('matched.csv',detail);save('exceptions.csv',lost)
    return detail
def mech(db):
    stats=[]
    for label,ts in [('all',mc)]+[(n,[t for t in mc if t.startswith(n+'_')]) for n in ('F2_120_35','F2_160_35','F4_120_35')]:
        for a,b in [('Both','Before'),('Both','First'),('First','Sequential'),('Both','Sequential'),('Sequential','SeqBefore'),('Both','NoLocal'),('Both','OneLevel')]:
            stats.append(compare(db,ts,a,b,label))
    save('mechanisms.csv',stats)
    return stats
def many(db):
    curves=[]
    for n in range(2,9):
        seq=[db[(f'F2_120_35_{i:02d}'if n==2 else f'Q{n}_{i:02d}'),'Scale']for i in range(1,51)]
        if n==2:assert all(v['winner']==db[v['tag'],'Both']['winner']for v in seq)
        c=[v['cpu']for v in seq];q=st.quantiles(c,n=4,method='inclusive')
        ok=[v for v in seq if v['J']]
        curves.append(dict(scenes=n,N=len(seq),ok=len(ok),requests=120*n,mean_J=avg([v['J']for v in ok]),mean_mJ=avg([1000*v['J']/v['N']for v in ok]),cpu=avg(c),q25=q[0],q50=q[1],q75=q[2],checks=avg([v['checks']or 0 for v in seq]),tuned=avg([v['tuned']or 0 for v in seq])))
    save('scaling.csv',curves);save('thermal.csv',[db[t,'Both']for t in sorted(heat)])
if __name__=='__main__':
    final='--partial'not in sys.argv
    db=loadall(final)
    print('checked',len(db),collections.Counter(a for t,a in db))
    if final:
        detail=collate(db);mr=mech(db);many(db)
        for r in read(T/'comparison.csv'):
            if r['group']=='total'and r['scope']!='five_no_advance':print(*(r[k]for k in ['reference','scope','n','ref_ok','ok','paired','mean','better','worse']))
        print('unique,missed,proven',*[sum(q[k]for q in detail) for k in ['only_proposed','missed','proven']])
        for r in mr[:7]:print(r['method'],r['reference'],r['ok'],r['ref_ok'],r['mean'])

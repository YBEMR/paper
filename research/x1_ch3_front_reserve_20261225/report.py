"""Rebuild comparisons from original runs. No scheduling or candidate construction."""
import sys,math
from pathlib import Path
from collections import Counter,defaultdict
from statistics import mean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b,split,confirm,summary
EPS=1e-6
cases=b.origin.read(b.P/'cases.json')
def labels(t):
    if t.startswith('P_'):return 'P'
    return t.rsplit('_',1)[0]

def pool(r,n=4):return r['initial'][:n]+r['after'][:n]
def win(r,z,n=4):
    return min((h for h in pool(r,n) if z[h]['safe']),key=lambda h:(z[h]['J'],h),default=None)
def same(r,v):
    return all(r[k]==v[k] for k in r if k not in ('cpu','wall'))

def check_run(job,cache):
    q=b.load(job);z=q['cert'];arms=q['arms']
    g,t,C=q['group'],q['tag'],q['limit']
    assert set(z)==set(q.pop('plans'))=={h for r in arms.values()for h in pool(r)}
    assert len({r['jobs']for r in arms.values()})==1
    for h,v in z.items():
        a=cache.pop((t,C,h))
        assert abs(float(a['J'])-v['J'])<1e-6 and int(a['valid'])==int(v['safe'])
        if v['safe']:assert float(a['upper'])<=C
    for name,r in arms.items():
        n=len(r['initial'])
        assert n==len(r['after'])<=4 and r['checks']<=384 and r['local']<=8*len(cases[t]['counts'])
        assert r['cpu']>0 and r['wall']<600 and n<=r['checks']
        assert r['winner']==win(r,z) and bool(r['winner'])==(r['status']=='ok')
        assert len({z[h]['mapping'] for h in r['initial']})==n
        assert all(z[h]['mapping']==z[i]['mapping']for h,i in zip(r['initial'],r['after']))
        if name in ('Reserve','Guard','Combined','Lite'):
            assert r['resume']==(n>=2 and not win(r,z,2))
            if n>2:assert r['resume'] and r['checks']>r['first_checks']
        else:assert not r['resume']
        for p in r['patch']:
            if p['chosen']:
                u=p['chosen']
                assert u[:3]==[7,11,0] and u[4:6]==[0,u[-1]//2] and p['high']-u[3]+1==p['attempts']
    return q

def unpack(jobs,file):
    data=b.read_csv(b.T/file)
    cache={(v['tag'],float(v['limit']),v['plan']):v for v in data}
    assert len(data)==len(cache)
    result={(t,m):check_run(job,cache)for job in jobs for _,_,t,m,_ in [job]}
    assert len(result)==len(jobs) and not cache
    return result

def prefix(v,full,z):
    n=2 if win(full,z,2) else 4
    for k in ['initial','after']:assert v[k]==full[k][:n]
    assert v['winner']==win(full,z,n)
    if n==4:assert v['checks']==full['checks']

def merge(primary,extra,rep):
    old={(v['tag'],int(v['cap_C'])*10,v['arm']):v for v in b.read_csv(b.OLD/'tables/per_case.csv.xz')
          if v['arm'] in ('Both','ColdRank','Two')}
    count=Counter()
    for (t,m),q in primary.items():
        a=q['arms'];z=q['cert']
        for name,oldname in [('Both','Both'),('NoFront','ColdRank')]:
            if (t,m,oldname) in old:
                v=old[t,m,oldname]
                assert (a[name]['winner'] or '')==v['winner'] and a[name]['status']==v['status'],(t,m,name)
                count[oldname]+=1
        if (t,m,'Two') in old:assert (win(a['Both'],z,2) or '')==old[t,m,'Two']['winner']
        if 'Reserve' in a:prefix(a['Reserve'],a['Both'],z)
        if 'Guard' in a:prefix(a['Guard'],a['Repair'],z)
        if 'Combined' in a and not a['Combined']['patch']:prefix(a['Combined'],a['NoFront'],z)
        if q['group']=='main':
            more=extra[t,m]
            for h,v in more['cert'].items():
                if h in z:assert z[h]==v
                z[h]=v
            a.update(more['arms'])
        if rep:
            r=rep[t,m];v=r['arms']
            assert same(v['Both'],a['Both'])
            assert same(v['Guard'],a.get('Guard',a.get('Reserve')))
            if q['group']=='main' and not v['Lite']['patch']:
                prefix(v['Lite'],a['RankRef'],z)
            if q['group']=='main' and v['Lite']['patch'] and v['Lite']['winner']:
                assert v['Lite']['initial']==a['Combined']['initial'] and v['Lite']['after']==a['Combined']['after']
    print('match archived per-case winners and failures',dict(count))
    assert count['Both']==550 and count['ColdRank']==250

def flatten(q,name,r,source='run'):
    z=q['cert'];h=r['winner'];v=z.get(h,{})
    t=q['tag'];n=len(r['initial'])
    return dict(group=q['group'],series=labels(t),tag=t,limit_C=q['limit'],arm=name,source=source,
                status=r['status'],J=v.get('J'),winner=h,peak_sample_C=v.get('peak'),upper_C=v.get('upper'),
                switches=v.get('sw'),mapping=v.get('mapping'),cpu_s=r['cpu'] if source=='run' else None,
                wall_s=r['wall'] if source=='run' else None,checks=r['checks'],trials=r['local'],
                tuned=n,first_checks=r['first_checks'],resume=int(r['resume']),extra_tuned=max(0,n-2)if r['resume']else 0,
                rescued=int(r['resume'] and bool(h)),patch_calls=len(r['patch']),
                patch_checks=sum(x['attempts']for x in r['patch']),new_entries=sum(bool(x['chosen'])for x in r['patch']),
                menu=r['menu'])

def rows(q):
    z=q['cert'];a=q['arms']
    out={name:flatten(q,name,r)for name,r in a.items()}
    if 'Reserve' in a:
        r=a['Reserve']
        h=win(r,z,2)
        status='ok' if h else ('temperature' if r['initial'] else r['status'])
        v=dict(r,status=status,winner=h,initial=r['initial'][:2],after=r['after'][:2],resume=False,checks=r['first_checks'])
        out['Two']=flatten(q,'Two',v,'prefix')
    return out

def compare(group,rs,name,base='Both',timing=True):
    pairs=[(v[name],v[base]) for v in rs]
    alts,refs=zip(*pairs)
    cnt=Counter(a['status'] for a in alts)
    good=[(a,z)for a,z in pairs if a['J'] and z['J']]
    diffs=[100*(a['J']/z['J']-1) for a,z in good]
    ta=sum(a['cpu_s'] or 0 for a in alts)
    tb=sum(z['cpu_s'] or 0 for z in refs)
    loss=sum(bool(z['J']) and not a['J']for a,z in pairs)
    win=sum(bool(a['J']) and not z['J']for a,z in pairs)
    worst=max(diffs,default=None)
    return dict(group=group,arm=name,base=base,n=len(rs),base_ok=sum(bool(z['J'])for z in refs),
        ok=cnt['ok'],lost=loss,gained=win,paired=len(good),
        mean_extra_pct=mean(diffs)if good else None,median_extra_pct=median(diffs)if good else None,
        max_extra_pct=worst,min_extra_pct=min(diffs,default=None),
        worst_tag=good[diffs.index(worst)][0]['tag'] if good and worst>EPS else None,
        better=sum(d<-EPS for d in diffs),equal=sum(abs(d)<=EPS for d in diffs),worse=sum(d>EPS for d in diffs),
        over_05=sum(d>0.5 for d in diffs),different_maps=sum(a['mapping']!=z['mapping']for a,z in good),
        proof=cnt['proof'],empty=cnt['empty'],timing=cnt['timing'],temperature=cnt['temperature'],uncertain=cnt['uncertain'],
        cpu_s=ta if timing and ta else None,base_cpu_s=tb if timing and ta else None,
        saved_pct=100*(1-ta/tb) if timing and ta and tb else None,
        base_paths=sum(z['tuned']for z in refs),paths=sum(a['tuned']for a in alts),
        resumes=sum(a['resume']for a in alts),with_extra=sum(bool(a['extra_tuned'])for a in alts),
        rescues=sum(a['rescued']for a in alts),patch_calls=sum(a['patch_calls']for a in alts))

def groups(rec):
    main={t:v for (t,m),v in rec.items() if m==800 and not t.startswith('P_')}
    assert len(main)==450
    yield 'main450',list(main.values())
    yield 'double400',[v for t,v in main.items() if not t.startswith('L8')]
    yield 'new300',[v for t,v in main.items() if t.startswith('N')]
    yield 'short100',[v for t,v in main.items() if t.startswith(('F2_120_19','N2_120_19'))]
    for label in sorted({labels(t) for t in main}):
        yield label,[v for t,v in main.items() if labels(t)==label]
    for limit in [740,760]:
        for p in ['','F','N']:
            yield f'{p}high_{limit//10}',[v for (t,m),v in rec.items() if m==limit and t.startswith(p)]
    yield 'pairs96',[v for (t,m),v in rec.items() if t.startswith('P_')]

def aggregate(primary,confirmation):
    rec={k:rows(q)for k,q in sorted(primary.items())}
    paired={k:rows(q)for k,q in sorted(confirmation.items())}
    allrows=[v for data in (rec,paired)for group in data.values() for v in group.values()]
    b.write('per_case.csv.xz',allrows)
    for data,file in [(rec,'comparison.csv'),(paired,'confirmation.csv')]:
        tab=[]
        for label,rs in groups(data):
            for a in sorted(set.intersection(*(set(row)for row in rs))-{'Both'}):
                tab.append(compare(label,rs,a,timing=a not in ('RankRef','TrialRef')))
            if data is paired:tab.append(compare(label,rs,'Lite','Guard'))
        b.write(file,tab)
        for r in tab:
            if r['group'] in ('double400','L8','main450','high_74','high_76','pairs96'):
                print(file,r['group'],r['arm'],r['base'],r['ok'],r['lost'],r['gained'],
                    *(round(r[k],6) if r[k]!=None else '-' for k in ('mean_extra_pct','max_extra_pct','saved_pct')),
                    r['resumes'],r['with_extra'],r['rescues'])
    differences=[];repair=[];resumes=[];compact=[]
    edge={(v['tag'],round(float(v['limit_C'])*10))for v in b.read_csv(b.OLD/'tables/boundary.csv')}
    for (t,m),row in rec.items():
        base=row['Both']
        if m==800 and not t.startswith('P_'):
            x=dict(tag=t,Both_J=base['J'],Both_cpu=base['cpu_s'])
            for a in ['RankRef','TrialRef','NoFront','Reserve','Combined','Guard','Lite']:
                r=paired[t,m][a] if a in ('Guard','Lite') else row[a]
                x[a+'_J']=r['J']
                x[a+'_pct']=100*(r['J']/base['J']-1) if base['J'] and r['J'] else None
                if x[a+'_pct']!=None and x[a+'_pct']>0.5 or bool(r['J'])!=bool(base['J']):
                    differences.append(dict(tag=t,arm=a,Both=base['J'],J=r['J'],extra_pct=x[a+'_pct']))
            compact.append(x)
        if 'Reserve' in row:
            r=row['Reserve']
            if r['resume'] or (t,m)in edge:
                item=dict(tag=t,limit_C=m/10,edge=int((t,m) in edge),Two=row['Two']['status'],
                    Both_J=base['J'],Reserve_J=r['J'],resumed=r['resume'],first_checks=r['first_checks'],
                    total_checks=r['checks'],paths=r['tuned'],rescued=r['rescued'],
                    winner_upper_C=r['upper_C'],Guard_J=paired[t,m]['Guard']['J'],Lite_J=paired[t,m]['Lite']['J'])
                v=primary[t,m]['arms']['Reserve'];h=r['winner']
                item['selected_path']=next((i+1 for i,duo in enumerate(zip(v['initial'],v['after'])) if h in duo),None)
                resumes.append(item)
        if 'Repair' in row:
            ok,step=summary.relaxed(cases[t])
            r=row['Repair'];a=primary[t,m]['arms']['Repair']
            assert ok or not r['J']
            repair.append(dict(tag=t,counts=cases[t]['counts'],relaxed=ok,base=base['status'],repair=r['status'],
                base_menu=base['menu'],menu=r['menu'],attempts=r['patch_checks'],added=r['new_entries'],
                chosen=[p['chosen'] for p in a['patch'] if p['chosen']],J=r['J'],upper_C=r['upper_C'],
                Guard_J=paired[t,m]['Guard']['J'],Lite_J=paired[t,m]['Lite']['J']))
    b.write('energy.csv',compact)
    b.write('regressions_and_gains.csv',differences)
    b.write('resumes.csv',resumes)
    b.write('repair.csv',repair)

def thermal(primary,confirmation):
    thresh={}
    for file in ['thermal_grid.csv.xz','split_grid.csv.xz']:
        for r in b.read_csv(b.T/file):
            ident=r['tag'],r['plan']
            x=int(r['first_tenth'])
            assert thresh.setdefault(ident,x)==x
    diffs=[];stats=defaultdict(Counter);ids=defaultdict(set)
    for (t,m),q in sorted(primary.items()):
        if q['group']!='main':continue
        z=q['cert'];a=q['arms']
        for L in range(725,801):
            cap=L/10
            def choice(arm,n=4):
                return min((h for h in pool(a[arm],n) if thresh[t,h]<=L),key=lambda h:(z[h]['J'],h),default=None)
            w={arm:choice(arm)for arm in ('Both','NoFront','RankRef','TrialRef')}
            w['Two']=choice('Both',2)
            w['Reserve']=w['Two'] or w['Both']
            w['Guard']=choice('Repair',2) or choice('Repair') if 'Repair'in a else w['Reserve']
            w['Lite']=choice('RankRef',2) or w['RankRef']
            w['Combined']=choice('NoFront',2) or w['NoFront']
            if a['Combined']['patch']:
                # For these cases the old stream was empty. In the sole newly
                # solved input there is just one timed path under either order.
                assert not pool(a['Both']) and len(pool(a['Combined']))<=2
                assert len(pool(a['Repair']))<=2
                w['Lite']=choice('Combined')
                w['Combined']=choice('Combined')
            if (t,L)in primary:
                for variant in [primary[t,L],confirmation[t,L]]:
                    for name,r in variant['arms'].items():
                        if name in w:assert r['winner']==w[name],(t,L,name)
            for name,h in w.items():
                if name=='Both':continue
                g=w['Both']
                v='equal'
                if h and not g:v='gain'
                if not h and g:v='loss'
                if h and g and abs(100*(z[h]['J']/z[g]['J']-1))>EPS:v='energy'
                if v=='equal':continue
                stats[name][v]+=1
                ids[name,v].add(t)
                if v!='energy':
                    diffs.append(dict(tag=t,cap_C=cap,arm=name,effect=v,Both=g,alternative=h))
    tab=[]
    for a in sorted(set(w)-{'Both'}):
        v=stats[a]
        tab.append(dict(arm=a,inputs=450,caps=76,lost_tags=len(ids[a,'loss']),gained_tags=len(ids[a,'gain']),
                        lost_points=v['loss'],gained_points=v['gain'],diff_J_tags=len(ids[a,'energy']),diff_J_points=v['energy']))
    b.write('grid.csv',tab)
    b.write('grid_coverage_changes.csv',diffs)

if __name__=='__main__':
    b.check()
    primary=unpack(b.origin.read(b.P/'jobs.json'),'audit.csv.xz')
    extra=unpack(split.jobs(),'split_audit.csv.xz')
    rep=unpack(confirm.jobs(),'confirm_audit.csv.xz')
    merge(primary,extra,rep)
    aggregate(primary,rep)
    thermal(primary,rep)

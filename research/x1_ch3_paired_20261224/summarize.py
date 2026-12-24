"""Rebuild all analysis tables from the packs, old independent tables and audit.csv. Stdlib."""
import sys,os,json,statistics as st,collections,itertools,math,re,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from data import *
from collections import Counter,defaultdict
D=R.parent/'deps'
def num(x):
    return float(x) if x not in ('',None) else None
def mean(v):return st.mean(v) if v else None
def quant(v,q=.5):
    if not v:return None
    v=sorted(v);f=q*(len(v)-1);i=math.floor(f)
    return v[i]+(v[math.ceil(f)]-v[i])*(f-i)
def brief(v):
    return dict(mean_pct=mean(v),sd_pct=st.stdev(v) if len(v)>1 else None,median_pct=quant(v),q1_pct=quant(v,.25),q3_pct=quant(v,.75),
                min_pct=min(v,default=None),max_pct=max(v,default=None))
def pct(x,y):return 100*(1-x/y) if x is not None and y is not None else None
def compare(tab,tags,a,b,group,point,scope='pair',allarms=None):
    good=lambda t,k:tab[t].get(k) is not None
    ids=[t for t in tags if all(good(t,k) for k in (allarms or (a,b)))]
    v=[pct(tab[t][a],tab[t][b]) for t in ids]
    delta=[tab[t][b]-tab[t][a] for t in ids]
    return dict(group=group,point=point,scope=scope,method=a,reference=b,total=len(tags),
                method_safe=sum(good(t,a) for t in tags),reference_safe=sum(good(t,b) for t in tags),n=len(ids),
                method_J=mean([tab[t][a] for t in ids]),reference_J=mean([tab[t][b] for t in ids]),**brief(v),
                win=sum(d>1e-7 for d in delta),tie=sum(abs(d)<=1e-7 for d in delta),loss=sum(d< -1e-7 for d in delta))
def allpairs(tab,tags,group,point,arms=five):
    for b in arms[1:]:
        yield compare(tab,tags,arms[0],b,group,point)
        yield compare(tab,tags,arms[0],b,group,point,'common',arms)
def meta(c):
    return dict(k=len(c['counts'][0]),scenes=len(c['counts']),scene_s=c['scene_s'],
                requests=sum(map(sum,c['counts']))*c['scene_s'],rates='|'.join(' '.join(map(str,v)) for v in c['counts']),
                plant=c['plant'],profile=c.get('profile'),deadline_ms=c['deadline_ms'],tail_ms=c['tail_ms'],
                history_ms=c['history_period']//10 if c['history_period'] else None,ambient_C=c.get('ambient_C',35),limit_C=c['limit_C'])
def legacy():
    refs={r['tag']:r for r in read(D/'paper.csv')}
    formal={r['tag']:r for r in read(D/'formal.csv')}
    archive=json.loads((Path(os.environ['X'])/'pilot/algorithm/cases.json').read_bytes())
    tab={};seen={};tags=[];unique=[];grouped=defaultdict(list);rows=[]
    for t,h in refs.items():
        if h['group']!='formal':continue
        z=formal[t];c=archive[t]
        tab[t]={a:num(z['Exact' if a=='MP' else a]) for a in five}
        assert tab[t]['MP']==num(h['J'])
        first=seen.setdefault(h['full_input_hash'],t)
        tags.append(t)
        if first==t:unique.append(t)
        else:assert tab[t]==tab[first]
        sub='other'
        for name,p in [('E1',r'P[LMH][LMH][IW]'),('E2_two',r'D[12]_\d+'),('E2_four',r'same_flow_\d+'),
                       ('E3',r'T[12]_\d'),('E5',r'(?:alternate|heavy|ratio|hot|four_mix)_[348]')]:
            if re.fullmatch(p,t):
                grouped[name].append(t);sub=name
        rows.append(dict(tag=t,subgroup=sub,first_tag=first,**meta(c),full_input_hash=h['full_input_hash'],**tab[t],MP_status=h['status'],
                         peak_C=h['peak_C'],upper_C=h['upper_C'],**{'pct_vs_'+a:pct(tab[t]['MP'],tab[t][a]) for a in five[1:]}))
    assert len(unique)==86 and len(tags)==88 and len(grouped['E1'])==18 and len(grouped['E5'])==15
    save('legacy.csv',rows)
    grouped.update(as_archived=tags,unique=unique)
    for s in [3,4,8]:grouped[f'E5_S{s}']=[t for t in grouped['E5'] if t.endswith('_'+str(s))]
    save('legacy_summary.csv',[z for p,items in grouped.items() for z in allpairs(tab,items,'legacy',p)])
    save('legacy_cold.csv',read(D/'cold9.csv'))
    save('legacy_templates.csv',[r for r in read(D/'templates.csv') if r['arm']=='Exact'])
    replay=[]
    def validation(a,t,orig,status,J,sch,oldstatus,oldj,oldsch=None):
        x=num(oldj);diff=abs(J-x) if x is not None and J is not None else None
        replay.append(dict(arm=a,tag=t,archive=orig,status=status,old_status=oldstatus,J=J,old_J=x,abs_diff_J=diff,
                           same_delivery=int((J is None)==(x is None)),same_plan=int(sch==oldsch) if oldsch else None))
    for a,t in devtests():
        r=fetch(a,t);q=t[3:];x=tab[q][a]
        validation(a,t,q,r['status'],(r['certificate'] or {}).get('J'),r['winner'],'safe' if x is not None else 'no_delivery',x)
    for r in read(R/'controls.csv'):
        t=r['tag'];h=refs[t]
        validation('standalone',t,t,r['status'],num(r['J']),r['winner'],h['status'],h['J'],h['winner'])
    for h in (0,2600):
        for amb in (25,35,40):
            t=f'A{h}_{amb}';q=f"PHHI_{h or 'None'}_{amb}_80_Proposed_1";z=refs[q]
            if not path('MP',t).exists() and '--legacy' in sys.argv:continue
            r=fetch('MP',t)
            assert r['jobs_hash']==z['jobs_hash']
            validation('MP',t,q,r['status'],(r['certificate'] or {}).get('J'),r['winner'],z['status'],z['J'],z['winner'])
    save('replay.csv',replay)
    print('legacy groups', {p:len(ids) for p,ids in grouped.items()},'replay',len(replay),max((r['abs_diff_J'] or 0) for r in replay))
def attempt_meta(r):
    att=r.get('attempts',[])
    why=[(s.get('why') or 'delivered').split(':')[0] for s in att]
    return dict(attempts=len(att),failed_attempts=sum(v!='delivered' for v in why),
        local_timeouts=sum('subproblem_time_limit' in v for v in why),
        setting_timeouts=sum('wall-clock' in v or v=='budget' for v in why),
        no_incumbent=sum('milp_no_incumbent' in v for v in why),
        incumbents=sum(s.get('stats',{}).get('nonoptimal_incumbents',0) for s in att),
        reuse=sum(s.get('stats',{}).get('exact_block_reuse',0) for s in att))
def early(plan,c):
    if plan is None:return None
    last=[6,11]
    event=[]
    pos=0
    for index,counts in enumerate(c['counts']):
        stop=pos+sum(counts)*c['scene_s']
        event.extend((s,f,index) for f,s,e in plan[pos:stop])
        pos=stop
    assert pos==len(plan)
    advances=[]
    for s,f,index in sorted(event):
        u=int(f>=8)
        if f!=last[u]:
            adv=index*c['scene_s']*10000-(s-5)
            if adv>0:advances.append(adv)
        last[u]=f
    return len(advances),max(advances,default=0)
def analyze():
    panels_by=defaultdict(list);order={}
    for g,p,i,t in panels:
        panels_by[g,p].append(t)
        if i:order[t]=i
    rows=[];tab=defaultdict(dict);detail={};attempts=[];search={};winners={}
    audits={(r['tag'],r['arm']):r for r in read(T/'audit.csv')}
    assert len(audits)==2496
    for a,t in targets():
        r=fetch(a,t);c=C[t]
        h=r.get('history',{})
        se=r.get('search',{});search[t,a]=se
        for i,q in enumerate(r.get('attempts',[]),1):
            cv=q.get('certificate',{})
            attempts.append(dict(tag=t,arm=a,index=i,setting=' '.join(map(str,q.get('setting',[]))),rho=q.get('rho'),adjust=q.get('adjust'),
                    first_failure=q.get('index'),reason=q['why'],safe=cv.get('safe'),J=cv.get('J'),s=q.get('s'),**q.get('stats',{})))
        for b,z in branches(r):
            v=z['certificate'] or {}
            u=audits[t,b]
            assert u['status']==z['status'] and u['winner']==(z['winner'] or '') and u['jobs_hash']==r['jobs_hash']
            assert (u['result']=='verified')==bool(v)
            row=dict(tag=t,arm=b,source=a,sample=order.get(t),**meta(c),status=z['status'],J=v.get('J'),peak_C=v.get('peak'),
                     upper_C=v.get('upper'),switches=v.get('switches'),reference_J=v.get('reference_J'),inlet_C=u['inlet_C'],
                     history_peak_C=h.get('peak'),history_upper_C=h.get('upper'),outcome=u['result'],winner=z['winner'],jobs_hash=r['jobs_hash'])
            if v:
                row['early_switches'],row['max_advance_ticks']=early(z['plan'],c)
                if a in ['Zhou','Li','cauws','CAserial']:assert row['early_switches']==0,(a,t)
            if a==b:
                row.update(wall_s=r['wall'],**attempt_meta(r))
                if 'search' in r:
                    row.update(timeout=se.get('timeout'),checks=se.get('screen_attempts'),local_hash=se.get('local_hash'),
                               seeds=sum(ev['stage']=='construct' for ev in se.get('events',[])),picks=len(se.get('seeds_for_joint',[])),certs=len(r['certs']))
            rows.append(row);detail[t,b]=row;tab[t][b]=v.get('J');winners[t,b]=z['winner']
    assert len(rows)==2482
    for t in ablation:
        assert search[t,'MP'].get('local_hash')==search[t,'S'].get('local_hash')
        for a,b in [('S','S0'),('MP','J0'),('MP','Jfirst'),('Jfirst','J0')]:
            if tab[t][b] is not None:assert tab[t][a]<=tab[t][b]+1e-7
    save('records.csv',rows);save('attempts.csv',attempts)
    base=sorted(t for t in C if t[0] in 'LD')
    assert len(base)==300
    save('comparison.csv',[dict(tag=t,sample=order[t],**meta(C[t]),**{a:tab[t][a] for a in five+['CAserial']},
        **{'pct_vs_'+a:pct(tab[t]['MP'],tab[t][a]) for a in five[1:]+['CAserial']}) for t in base])
    sections={(g,p):v for (g,p),v in panels_by.items() if g in ['E1','E2']}
    for g in ['E1','E2']:
        sections[g,'all']=[t for (section,p),ts in panels_by.items() if section==g for t in ts]
    sections['unique','all']=base
    for k in [2,4]:sections['unique',f'{k}k']=[t for t in base if len(C[t]['counts'][0])==k]
    for name,arms in [('paired',five),('serial',['MP','Zhou','Li','CAserial','niknafs'])]:
        save(name+'.csv',[z for (g,p),ts in sections.items() for z in allpairs(tab,ts,g,p,arms)])
    stable=[]
    for pass_id,arms in [('original',five),('serial',['MP','Zhou','Li','CAserial','niknafs'])]:
        for g,levels in [('E1',[80,120,160]),('E2',[19,25,35])]:
            for k in [2,4]:
                points=[f'{k}k_{rate}' for rate in levels]
                groups=[sections[g,p] for p in points]
                assert all([order[t] for t in ids]==list(range(1,31)) for ids in groups)
                for b in arms[1:]:
                    for kind,req in [('balanced_pair',('MP',b)),('balanced_common',arms)]:
                        keep=[i for i in range(30) if all(tab[ts[i]][a] is not None for ts in groups for a in req)]
                        for point,ts in zip(points,groups):
                            result=compare(tab,[ts[i] for i in keep],'MP',b,g,point,kind,req)
                            stable.append(dict(pass_id=pass_id,eligible=30,sample_ids=' '.join(str(i+1) for i in keep),**result))
    save('balanced.csv',stable)
    checks=[]
    for label,arms in [('original',five),('serial',['MP','Zhou','Li','CAserial','niknafs'])]:
        for (g,p),ts in sections.items():
            restricted=[t for t in ts if all(tab[t][a] is not None for a in arms) and not detail[t,'MP']['early_switches']]
            for b in arms[1:]:
                z=compare(tab,ts,'MP',b,g,p,'common',arms)
                y=compare(tab,restricted,'MP',b,g,p,'common_no_MP_early_switch',arms)
                checks.append(dict(pass_id=label,original_common_n=z['n'],excluded=z['n']-y['n'],**y))
    save('no_advance.csv',checks)
    coverage=[]
    for (g,p),ts in sections.items():
        for a in five+['CAserial']:
            states=Counter(detail[t,a]['status'] for t in ts)
            coverage.append(dict(group=g,point=p,arm=a,total=len(ts),safe=states['safe'],safe_pct=100*states['safe']/len(ts),
                proven=states['proven_infeasible'],no_winner=states['no_safe_schedule_found'],invalid_history=states['invalid_history'],
                local_timeout_cases=sum(detail[t,a]['local_timeouts']>0 for t in ts),setting_timeout_cases=sum(detail[t,a]['setting_timeouts']>0 for t in ts),
                incumbent_cases=sum(detail[t,a]['incumbents']>0 for t in ts),no_incumbent_cases=sum(detail[t,a]['no_incumbent']>0 for t in ts)))
    save('coverage.csv',coverage)
    change=[]
    for (g,p),ts in sections.items():
        ca,cs='cauws','CAserial'
        z=compare(tab,ts,cs,ca,g,p)
        z.update(gained=sum(tab[t][ca] is None and tab[t][cs] is not None for t in ts),
                 dropped=sum(tab[t][cs] is None and tab[t][ca] is not None for t in ts),
                 changed_winner=sum(winners[t,cs]!=winners[t,ca] for t in ts))
        for b in [ca,cs]:
            vals=[detail[t,b] for t in ts]
            for k in ('local_timeouts','incumbents','setting_timeouts','no_incumbent','attempts','reuse'):
                z[b+'_'+k]=sum(s[k] for s in vals)
        change.append(z)
    save('replay_cauws.csv',change)
    thermal=[]
    for (g,p),ts in panels_by.items():
        if not g.startswith('E3'):continue
        t,=ts
        r=detail[t,'MP'];j=r['J'];q=r['reference_J']
        thermal.append(dict(group=g,point=p,**r,margin_C=r['limit_C']-r['upper_C'] if j else None,
                            above_reference_J=j-q if j else None))
    save('thermal.csv',thermal)
    arms={'S0':'S0','S1':'S','J0':'J0','J1':'MP','Jfirst':'Jfirst','Narrow':'Narrow'}
    ab={t:{a:tab[t][b] for a,b in arms.items()} for t in sorted(ablation)}
    save('ablation.csv',[dict(tag=t,**v,**{k+'_status':detail[t,b]['status'] for k,b in arms.items()},
                               J1_checks=detail[t,'MP']['checks'],S1_checks=detail[t,'S']['checks'],J1_picks=detail[t,'MP']['picks'],S1_picks=detail[t,'S']['picks']) for t,v in ab.items()])
    parts={p:v for (g,p),v in panels_by.items() if g=='E4'}
    parts['all']=sorted(ablation)
    comp=[]
    for p,ts in parts.items():
        for a,b in [('J0','S0'),('J1','J0'),('S1','S0'),('J1','S1'),('Jfirst','S1'),('J1','Jfirst'),('J1','Narrow')]:
            for scope,ref in [('pair',None),('common',list(arms))]:
                r=compare(ab,ts,a,b,'E4',p,scope,ref)
                ids=[t for t in ts if all(ab[t][v] is not None for v in (ref or [a,b]))]
                r.update(same_plan=sum(winners[t,arms[a]]==winners[t,arms[b]] for t in ids))
                comp.append(r)
    save('mechanism.csv',comp)
    scaled=[];ss=[]
    for k in range(2,9):
        tags=panels_by['E5',f'S{k}'];assert len(tags)==30
        q=[]
        for t in tags:
            i=order[t]
            if k==2:assert winners[t,'MP']==winners[t,'Scale'] and tab[t]['MP']==tab[t]['Scale']
            else:assert C[t]['counts'][:-1]==C[panels_by['E5',f'S{k-1}'][i-1]]['counts']
            row=detail[t,'Scale'];elapsed=row['wall_s'];j=row['J']
            q.append(dict(tag=t,sample=i,scenes=k,requests=k*120,status=row['status'],wall_s=elapsed,J=j,
                          mJ_request=1000*j/(k*120) if j else None,checks=row.get('checks'),picks=row.get('picks'),certs=row.get('certs')))
        scaled+=q
        wall=[r['wall_s'] for r in q];vals=[r['J'] for r in q if r['J'] is not None]
        ss.append(dict(scenes=k,requests=k*120,total=len(q),safe=len(vals),median_s=quant(wall),q1_s=quant(wall,.25),q3_s=quant(wall,.75),
                       min_s=min(wall),max_s=max(wall),mean_J=mean(vals),mean_mJ_request=mean([j*1000/(120*k) for j in vals]),
                       sd_mJ_request=st.stdev(vals)*1000/(120*k) if len(vals)>1 else None))
    save('scale.csv',scaled);save('scale_summary.csv',ss)
    print('new records',len(rows),'unique five-method inputs',len(base),'E4',len(ab),'timings',len(scaled))
if __name__=='__main__':
    locked()
    legacy()
    if '--legacy' not in sys.argv:analyze()

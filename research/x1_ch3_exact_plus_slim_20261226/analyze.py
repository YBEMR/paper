"""All successes use matched inputs. Keep new data and the two old repeats separate."""
from pathlib import Path
import sys,os,csv,lzma,math,itertools,collections
from statistics import fmean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
from follow import *
X0='ExactPlus'
lit=['Zhou','Li','CAuWS','Yao-GE']
short=list(V)
A=short+lit
T=out
mains=sorted(main)
held=sorted(new)
heat=sorted(hset)
allcases=sorted(main|hset)
subset='--internal' in sys.argv
early='--first' in sys.argv
if early:
    short=list(pilot.V);A=short+lit;held=[]
full=not (subset or early)
if not full:
    T=S/('early'if early else 'internal')
    T.mkdir(parents=True,exist_ok=True)
postrun=full and '--core'not in sys.argv
if postrun:
    import post
    V.update({a:V[b]for a,b in post.parents.items()})
    short.extend(post.parents)
    A=short+lit
    for a in post.parents:ind[a]='I_'+a;ref[a]='R_'+a
elif full:T=S/'core';T.mkdir(parents=True,exist_ok=True)
D={}
def add(r):
    a=r['arm'];t=r['tag']
    assert t in cases and (t,a)not in D
    assert (r['status']=='ok')==bool(r['J']) and (not r['J']or float(r['upper_C'])<=80)
    assert float(r['cpu_s'])>0
    for k in ('cpu_s','wall_s','J','upper_C'):
        r[k]=float(r[k])if r[k]else None
    D[t,a]=r
for b in ([1]if early else [1,2]if not postrun else [1,2,3]):
    with lzma.open(out/f'calls{b}.csv.xz','rt')as f:
        for r in csv.DictReader(f):add(r)
for r in read(Z/'tables/calls.csv'):
    if r['arm']in lit and r['tag']in main:add(r)
if full:
    for r in read(out/'lit_extra.csv'):add(r)
    meta={x['tag']:x for x in read(out/'inputs1.csv')}
    for r in read(out/'lit_inputs.csv'):
        a=meta[r['tag']]
        assert r['jobs']==a['jobs'] and r['input_key']==a['input_key'] and abs(float(r['inlet_C'])-float(a['inlet_C']))<1e-6
    assert len(D)==40000+16150+4*1850+9700*postrun
    if postrun:
        for t in cases:
            x,y=D[t,X0],D[t,'Mirror']
            for k in ['winner','J','status','checks','seeds','tuned','upper_C','menu_hash']:assert x[k]==y[k]
for t in pilot.cases:
    if early:break
    x,y=D[t,X0],D[t,'Repeat']
    for k in ['winner','J','status','checks','seeds','tuned','upper_C','menu_hash']:assert x[k]==y[k]
    for a,b in [('Short','Twin'),('Lean','Lean2')]:
        x,y=D[t,a],D[t,b]
        assert x['menu_hash']==y['menu_hash']
        if y['J']:assert x['J'] and x['J']<=y['J']+1e-8
def ok(t,a):return D[t,a]['status']=='ok'
def val(t,a):return D[t,a]['J']
def cpu(t,a):return 1000*D[t,a]['cpu_s']
def mean(q):
    l=list(q)
    return fmean(l) if l else ''
def pct(l,q):
    if not l:return ''
    v=sorted(l);return v[math.ceil(len(v)*q)-1]
def share(ts,aa):return [t for t in ts if all(ok(t,a)for a in aa)]
def stats(ts,aa,**g):
    same=share(ts,aa)
    for a in aa:
        z=[cpu(t,a)for t in ts];n=len(ts);s=sum(ok(t,a)for t in ts)
        yield dict(**g,arm=a,n=n,solved=s,pct=s*100/n,common=len(same),J=mean(val(t,a)for t in same),
         mJ_req=mean(1000*val(t,a)/sum(map(sum,cases[t]['counts']))for t in same),cpu_ms=fmean(z),
         median_ms=median(z),p90_ms=pct(z,.9),wall_ms=fmean(1000*D[t,a]['wall_s']for t in ts))
def pair(ts,a,b,**g):
    co=share(ts,[a,b])
    na=sum(ok(t,a)for t in ts);nb=sum(ok(t,b)for t in ts)
    ja=[val(t,a)for t in co];jb=[val(t,b)for t in co]
    change=[(u/v-1)*100 for u,v in zip(ja,jb)]
    ca=mean(cpu(t,a)for t in ts);cb=mean(cpu(t,b)for t in ts)
    ca2=mean(cpu(t,a)for t in co);cb2=mean(cpu(t,b)for t in co)
    w=sum(x+1e-6<y for x,y in zip(ja,jb));l=sum(x>y+1e-6 for x,y in zip(ja,jb))
    return dict(**g,A=a,B=b,n=len(ts),solved_a=na,solved_b=nb,gain=na-len(co),lost=nb-len(co),net=na-nb,
        pct_a=na*100/len(ts),pct_b=nb*100/len(ts),common=len(co),J_a=mean(ja),J_b=mean(jb),energy_delta_pct=mean(change),
        sum_delta_pct=(100*(sum(ja)/sum(jb)-1)if co else ''),a_better=w,tie=len(co)-w-l,b_better=l,
        p95_delta_pct=pct(change,.95),worst_pct=max(change,default=''),cpu_a_ms=ca,cpu_b_ms=cb,
        cpu_delta_pct=100*(ca/cb-1),common_cpu_a_ms=ca2,common_cpu_b_ms=cb2,
        same_plan=sum(bool(D[t,b]['winner'])and D[t,a]['winner']==D[t,b]['winner']for t in co)if a not in lit and b not in lit else '')
def timing_ref(a,ts):return 'Mirror' if postrun and a in post.parents else 'Repeat' if a in extra and ts[0]not in new else X0
def output(name,rows):write(T/(name+'.csv'),rows)
groups=collections.defaultdict(list);levels=collections.defaultdict(list)
for x in layout:
    assert key(cases[x['tag']])==x['input_key']
    g=['','rate','deadline','scenes'][x['experiment']]
    groups[g].append(x['tag']);levels[g,x['classes'],x['level']].append(x['tag'])
assert list(map(len,groups.values()))==[600,600,350] and set(sum(groups.values(),[]))==main
for x in thermal:levels['ambient',2,x['ambient']].append(x['tag'])
panels=dict(main=mains,**groups,thermal=heat,unique1850=allcases,
    two=[t for t in mains if dim(t)==2],four=[t for t in mains if dim(t)==4],
    validation=fresh,focus=sorted(focus))
if held:
    panels['new']=held
    for t in held:panels.setdefault(t.rsplit('_',1)[0],[]).append(t)
for t in fresh:panels.setdefault(t.rsplit('_',1)[0],[]).append(t)
for x in [21,23,25]:panels['focus'+str(x)]=[t for t in sorted(focus) if cases[t]['deadline_ms']==x]
paper={k:q for k,q in panels.items()if k in ('main','rate','deadline','scenes','two','four')or(full and k in ('thermal','unique1850'))}
output('versions',[pair(q,a,timing_ref(a,q),panel=k)for k,q in panels.items()for a in short])
output('all_common',[v for k,q in paper.items() for v in stats(q,A,panel=k)])
output('five_way',[v for k,q in paper.items()for a in short for v in stats(q,[a]+lit,panel=k,version=a)])
output('literature_pairs',[pair(q,a,b,panel=k)for k,q in paper.items()for a in short for b in lit])
output('levels',[v for (g,k,l),q in sorted(levels.items())for v in stats(q,A if g in paper or full else short,axis=g,classes=k,level=l)])
output('level_pairs',[pair(q,a,timing_ref(a,q),axis=g,classes=k,level=l)for (g,k,l),q in sorted(levels.items())for a in short])
contrasts=[('Energy',X0),('NoDP',X0),('Four','Energy'),('Two','Four'),('One','Two'),('Plain','Four'),('Local','Four'),
           ('Init','Four'),('Short','Local'),('Short','Init'),('Quota','Four'),('Prefix','Four'),('Direct','Prefix'),
           ('Direct','Short'),('Lean','Short'),('Twin','Short'),('Lean2','Lean'),('Lean2','Twin'),('Lean2','Short'),('Final','Init'),('Bare','Lean'),('Bare','Final')]
output('contrasts',[pair(q,a,b,panel=k)for k,q in panels.items()if k in ('main','rate','deadline','scenes','thermal','new','validation','focus')
                     for a,b in contrasts if a in short and b in short])
def detail(t):
    c=cases[t]
    return dict(tag=t,classes=dim(t),rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],scenes=len(c['counts']),ambient=c['ambient_C'])
def flat(t,aa):
    r=detail(t)
    for a in aa:
        x=D[t,a]
        r.update({a+'_status':x['status'],a+'_J':x['J']if x['J']else '',a+'_cpu_s':x['cpu_s']})
    return r
output('paired',[flat(t,A)for t in mains])
output('temperature_paired',[flat(t,A if full else short) for t in heat])
output('validation',[flat(t,short)for t in fresh+sorted(focus)+held])
qchanges=[]
for g,q in [('main',mains),('extra_heat',sorted(hset-main)),('old300',fresh),('old150',sorted(focus)),('new',held)]:
    for t in q:
        for a in short:
            if ok(t,a)==ok(t,X0):continue
            qchanges.append(dict(panel=g,**detail(t),arm=a,change='gain'if ok(t,a)else 'lost',
                status_a=D[t,a]['status'],status_base=D[t,X0]['status'],base_plan=D[t,X0]['winner'],plan_a=D[t,a]['winner']))
output('changes',qchanges)
output('joint',[pair(q,a,ind[a],scenes=n)for n,q in [('all',groups['scenes'])]+[(l,q)for (g,k,l),q in sorted(levels.items())if g=='scenes'] for a in short])
heatrows=[]
for r,l in itertools.product(['all',128,144,160],['all',25,30,35,40]):
    q=[x['tag']for x in thermal if r in ('all',x['rate'])and l in ('all',x['ambient'])]
    for a in short:
        p=pair(q,a,ref[a],rate=r,ambient=l)
        for k,b in zip(('A','B'),(a,ref[a])):
            p[k+'_rejected']=sum(D[t,b]['status']=='temperature'for t in q)
            p[k+'_hot']=sum(int(D[t,b]['unsafe'])>0 for t in q)
        heatrows.append(p)
output('heat',heatrows)
gridmap={(x['rate'],x['ambient'],x['pair']):x['tag']for x in thermal}
def matched(a):
    temps=[25,30,35,40]
    z=[(r,i)for r in [128,144,160]for i in range(1,51)if all(ok(gridmap[r,l,i],b)for l in temps for b in [a,ref[a]])]
    for l in temps:yield pair([gridmap[r,l,i]for r,i in z],a,ref[a],ambient=l)
output('matched_heat',[r for a in short for r in matched(a)])
def operation(q,a):
    r=[D[t,a]for t in q]
    return dict(arm=a,n=len(r),**{k:sum(z['status']==k for z in r)for k in ('ok','timing','proof','empty','temperature')},
                rescued=(''if postrun and a in post.parents else sum(z['J']is not None and not z['init_J']for z in r)),
                **{field:mean(float(z[field])for z in r)for field in ['checks','seeds','tuned','certs','menu_n','supplements',
                                  'menu_ms','candidate_ms','nomination_ms','refine_ms','certificate_ms']})
output('operations',[dict(panel=k,**operation(q,a))for k,q in panels.items() if k in ('main','scenes','thermal','new')for a in short])
if not early:output('repeat',[pair(q,'Repeat',X0,panel=k)for k,q in panels.items()if q[0]not in new]+([pair(q,'Mirror',X0,panel=k)for k,q in panels.items()]if postrun else []))
failures={x['tag']:x['result']for x in read(P/'tables/failures.csv')}
long15={r['tag']for r in read(X/'tables/long15.csv')}
output('recovery',[dict(arm=a,original=sum(ok(t,a)and t not in failures for t in mains),
       previously_missed=sum(ok(t,a)and failures.get(t)=='miss'for t in mains),
       unresolved=sum(ok(t,a)and failures.get(t)=='unknown'for t in mains),
       old15_kept=sum(ok(t,a)for t in long15),old15_reproduced=sum(D[t,a]['winner']==D[t,X0]['winner']for t in long15))
       for a in short])
assert not any(ok(t,a)for t in mains if failures.get(t)=='infeasible'for a in A)
print('ANALYZED',len(D),len(short),len(paper))
def risk(ts,a,b,**g):
    z=share(ts,[a,b]);pctdiff={t:100*(val(t,a)/val(t,b)-1)for t in z}
    hi=max(pctdiff,key=pctdiff.get,default=None)
    return dict(**g,A=a,B=b,common=len(z),median_pct=median(pctdiff.values())if z else '',
       p95_pct=pct(list(pctdiff.values()),.95),higher_1pct=sum(x>1 for x in pctdiff.values()),
       higher_3pct=sum(x>3 for x in pctdiff.values()),higher_5pct=sum(x>5 for x in pctdiff.values()),
       lower_1pct=sum(x< -1 for x in pctdiff.values()),lower_3pct=sum(x< -3 for x in pctdiff.values()),
       worst=hi,worst_pct=pctdiff.get(hi,''),worst_a_J=val(hi,a)if hi else '',worst_b_J=val(hi,b)if hi else '')
output('risk',[risk(q,a,X0,panel=k)for k,q in panels.items()if k in ('main','scenes','deadline','thermal','new','validation','focus')for a in short])
def depth(ts,a,b,**g):
    inputs=share(ts,[a,b])
    assert not any(ok(t,b) and not ok(t,a)for t in ts)
    assert all(val(t,a)<val(t,b)+1e-6 for t in inputs)
    return dict(**g,more=a,fewer=b,n=len(ts),recovered=sum(ok(t,a)and not ok(t,b)for t in ts),
      improved=sum(val(t,a)+1e-6<val(t,b)for t in inputs),
      improved_1pct=sum(val(t,a)<.99*val(t,b)for t in inputs),common=len(inputs),
      ms_per_input=mean(cpu(t,a)-cpu(t,b)for t in ts),
      increase_pct_if_fewer=mean(100*(val(t,b)/val(t,a)-1)for t in inputs))
output('depth',[depth(q,a,b,panel=k)for k,q in panels.items()if k in ('main','scenes','deadline','thermal','new','validation','focus')
   for a,b in [('Two','One'),('Four','Two'),('Short','Twin'),('Lean','Lean2')] if b in short and a in short])
output('heat_rates',[r for rate,temp in itertools.product([128,144,160],[25,30,35,40])
   for r in stats([x['tag'] for x in thermal if x['rate']==rate and x['ambient']==temp],A if full else short,rate=rate,ambient=temp)])
# Exact diagnostic, no estimated CPU: in both quota generators a supplement is
# entered iff a required scene has zero ordinary candidates. Disabling it then
# makes every such case unsolvable by that particular candidate construction.
def empty_effect(q,a,panel):
    bad=[t for t in q if int(D[t,a]['supplements'])]
    success=sum(ok(t,a)for t in q)
    dependent=sum(ok(t,a)for t in bad)
    return dict(panel=panel,arm=a,n=len(q),triggers=len(bad),success=success,dependent=dependent,
                without=success-dependent,pct_without=100*(success-dependent)/len(q))
output('supplement',[empty_effect(q,a,p)for p,q in panels.items()if p in ('main','deadline','rate','scenes','thermal','new','focus','validation')
   for a in short if V[a].menu!='Prefix'])
for p,q in [('main',mains),('scenes',groups['scenes'])]:
    old=next(r for r in read(X/'tables/versions.csv')if r['group']==p and r['arm']=='Exact')
    e=empty_effect(q,X0,p)
    assert int(old['solved'])==e['without']

# Fix one intersection shared by the alternatives of most interest and all four literature controls.
selection=[a for a in ['ExactPlus','Four','Two','Init','Quota','Short','Lean','Final','Bare'] if a in short]+lit
output('shortlist',[v for k,q in paper.items() for v in stats(q,selection,panel=k)])
output('uniform',[v for k,q in paper.items() for v in stats(q,[a for a in A if a not in ('Prefix','Direct')],panel=k)])
if postrun:
    output('post_effect',[pair(q,a,b,group=k)for k,q in {'all':sorted(cases),'main':mains,
        'thermal':heat,'scenes':groups['scenes'],'new':held}.items()for a,b in post.source.items()
        if not a.startswith(('R_','I_'))]+[pair(q,a,b,group='control')for a,b in post.source.items()
        for q in [heat if a.startswith('R_')else groups['scenes']]if a.startswith(('R_','I_'))])
    output('full2600',[pair(sorted(cases),a,X0,scope='mixed')for a in short])
# Keep the original D282 labels intact. A returned and independently checked schedule
# establishes existence even for an input that used to be marked unresolved.
if postrun:
    prior_status={x['tag']:x for x in read(X/'tables/failures.csv')}
    def unresolved(t):
        old=prior_status[t]
        assert old['previous']==failures[t] and old['ExactPlus']==D[t,X0]['status']
        sources=[a for a in A if ok(t,a)]
        verdict=failures[t] if failures[t]!='unknown'or not sources else 'miss'
        if verdict=='infeasible':assert not sources
        return dict(**detail(t),old=failures[t],current=verdict,base_status=old['ExactPlus'],
            Lean_status=D[t,'Lean']['status'],Bare_status=D[t,'Bare']['status'],solvers='|'.join(sources),
            witness=next((D[t,a]['winner']for a in short if ok(t,a)),''),hybrid=old['Hybrid'])
    output('boundary',[unresolved(t)for t in mains if not ok(t,X0)])
# At a temperature with no common success, leave the energy cells empty.
if full:
    temps=[(lv,ts)for (g,k,lv),ts in sorted(levels.items())if g=='ambient']
    output('ambient_pairs',[pair(q,a,b,ambient=l)for l,q in temps for a in short for b in lit])
    output('ambient_coverage',[s for l,q in temps for s in stats(q,selection,ambient=l)])
    ge=[]
    for f in sorted(saved.glob('w_*.jsonl.xz')):
        with lzma.open(f)as stream:
            for line in stream:
                z=json.loads(line)['GE'];t=z['tag']
                if cases[t]['ambient_C']!=40:continue
                assert not ok(t,'Yao-GE') and z['trial']==0
                p=z['attempts'][0]if z['attempts']else {}
                c=p.get('greedy_cert') or {}
                assert bool(z['proof'])!=bool(p)
                assert all(not x[2] and not x[3] for x in p.get('trace',[]))
                assert not c or not c['safe']
                why=p.get('why','proof')
                ge.append(dict(tag=t,rate=sum(cases[t]['counts'][0]),reason=why,
                    seed=p.get('seed',''),greedy_inserted=p.get('inserted',''),greedy_peak_C=c.get('peak',''),
                    different_timing_feasible=p.get('unique_timed',''),elite_copies=p.get('elite_copies',''),
                    evaluated_populations=len(p.get('trace',[])),positive_fitness=sum(x[2]for x in p.get('trace',[]))))
    assert len(set(r['tag']for r in ge))==len(ge)==150
    output('yao40',sorted(ge,key=lambda r:r['tag']))

"""Paired energy, reliability and time on the existing Ch4 holdout. Standard library only."""
from collections import Counter,defaultdict
from statistics import fmean,median
import math,csv,random
import records as b
arms=b.ARMS
def mean(x):
    seq=list(x)
    return fmean(seq) if seq else None
def pct(x,q):
    return sorted(x)[math.ceil(q*len(x))-1] if x else None
def ratio(x,y):return x/y if y else None
def energy(d):return d['cert'][d['winner']][1] if d['winner'] else None
def margin(d):return d['cert'][d['winner']][3] if d['winner'] else None
def compare(x,y):
    if not x['winner'] or not y['winner']:return None
    return 100*(energy(y)/energy(x)-1)
def phase(t):return len(b.CASES[t]['counts'][0])
def panels():
    p={'all':b.TAGS}
    p['k2']=[t for t in b.TAGS if phase(t)==2]
    p['k4']=[t for t in b.TAGS if phase(t)==4]
    p['main']=sorted({r['tag']for r in b.M['layout']})
    for axis in ('rate','deadline','scenes','ambient'):
        items=[r for r in b.M['layout']if r['axis']==axis] if axis!='ambient' else b.M['thermal']
        p[axis]=[r['tag'] for r in items]
        for r in items:
            label=str(r['ambient'] if axis=='ambient' else r['level'])
            p.setdefault(axis+'_'+label,[]).append(r['tag'])
            if axis in ('deadline','rate'):
                p.setdefault(axis+'_'+label+'_k'+str(r['classes']),[]).append(r['tag'])
    p['tight']=[t for t in p['deadline'] if b.CASES[t]['deadline_ms']<=25]
    for core in sorted(set(cores.values())):p['core_'+str(core)]=[t for t in b.TAGS if cores[t]==core]
    p['MP_ok']=[t for t in b.TAGS if data[t]['MP']['winner']]
    p['B_dp_called']=[t for t in b.TAGS if data[t]['B']['dp']]
    p['B_dp_skipped']=[t for t in b.TAGS if not data[t]['B']['dp']]
    assert [len(p[k]) for k in ('main','k2','k4','tight','ambient_40')]==[1400,1300,550,400,150]
    assert all(v and len(v)==len(set(v))for v in p.values())
    return p
def summary(label,tags,a):
    rows=[data[t][a]for t in tags]
    status=Counter(z['status']for z in rows)
    all_ok=[data[t][a] for t in tags if all(data[t][x]['winner'] for x in arms)]
    cpu=[z['cpu']*1000 for z in rows]
    dp=[z['dp']*1000 for z in rows]
    return dict(panel=label,arm=a,n=len(rows),solved=status['ok'],solve_pct=status['ok']*100/len(rows),common=len(all_ok),
        common_J=mean(energy(z) for z in all_ok),own_J=mean(energy(z) for z in rows if z['winner']),
        cpu_ms=mean(cpu),median_ms=median(cpu),p95_ms=pct(cpu,.95),max_ms=max(cpu),wall_ms=mean(z['wall']*1000 for z in rows),
        dp_ms=mean(dp),other_ms=mean(cpu)-mean(dp),dp_share_pct=100*sum(dp)/sum(cpu),
        menu_wall_ms=mean(z['stages'].get('menu',0)*1000 for z in rows),
        checks=mean(z['checks'] for z in rows),mappings=mean(len(z['pairs']) for z in rows),
        proof=status['proof'],empty=status['empty'],timing=status['timing'],temperature=status['temperature'])
def pair(label,tags,r,a):
    left=[data[t][r]for t in tags];right=[data[t][a]for t in tags]
    z=list(zip(left,right));common=[(x,y)for x,y in z if x['winner']and y['winner']]
    j=[compare(x,y)for x,y in common];diff=[energy(y)-energy(x)for x,y in common]
    ratios=[y['cpu']/x['cpu'] for x,y in z]
    q=sum(y['cpu'] for y in right)/sum(x['cpu'] for x in left)
    dp=sum(y['dp'] for y in right)-sum(x['dp'] for x in left)
    dc=sum(y['cpu'] for y in right)-sum(x['cpu'] for x in left)
    return dict(panel=label,base=r,arm=a,n=len(tags),matched=len(common),
        lost=sum(bool(x['winner']) and not y['winner'] for x,y in z),gained=sum(bool(y['winner']) and not x['winner']for x,y in z),
        status_changes=sum(x['status']!=y['status'] for x,y in z),
        menu_changes=sum(x.get('menu')!=y.get('menu')for x,y in z),
        check_changes=sum(x['checks']!=y['checks']for x,y in z),
        seed_changes=sum([p[0]for p in x['pairs']]!=[p[0]for p in y['pairs']]for x,y in z),
        tuned_changes=sum([p[1]for p in x['pairs']]!=[p[1]for p in y['pairs']]for x,y in z),
        certificate_changes=sum(x['cert']!=y['cert'] for x,y in z),
        plan_changes=sum(x['winner']!=y['winner'] for x,y in common),
        cheaper=sum(v<-1e-6 for v in diff),equal=sum(abs(v)<=1e-6 for v in diff),dearer=sum(v>1e-6 for v in diff),
        mean_J_delta=mean(diff),energy_pct=mean(j),max_pct=max(j,default=None),min_pct=min(j,default=None),
        cpu_multiplier=q,cpu_change_pct=100*(q-1),median_ratio=median(ratios),slower=sum(u>1 for u in ratios),
        cpu_extra_ms=1000*dc/len(tags),dp_extra_ms=1000*dp/len(tags),other_extra_ms=1000*(dc-dp)/len(tags),
        dp_multiplier=ratio(sum(y['dp'] for y in right),sum(x['dp'] for x in left)),
        wall_multiplier=sum(y['wall'] for y in right)/sum(x['wall'] for x in left))
def bootstrap(panels):
    # Cluster by base flow, stratified by number of classes. Paired resampling.
    rng=random.Random(2026122801)
    ids={}
    for z in b.M['layout']+b.M['thermal']:
        g=(z.get('classes',2),z['pair'])
        assert ids.setdefault(z['tag'],g)==g
    assert len(set(ids.values()))==100
    rows=[]
    for label,r,a in [('all','MP','A'),('all','A','B'),('k4','A','B'),('all','B','C'),('all','MP','C')]:
        clusters=defaultdict(lambda:[0.,0.,0.,0.,0.,0])
        for t in panels[label]:
            x,y=data[t][r],data[t][a]
            q=clusters[ids[t]]; cost=compare(x,y)
            for i,v in enumerate([x['cpu'],y['cpu'],x['dp'],y['dp'],cost or 0,int(cost is not None)]):q[i]+=v
        strata=[[clusters[key] for key in sorted(clusters)if key[0]==k]for k in (2,4)]
        draws=[]
        for _ in range(5000):
            sample=[rng.choice(g)for g in strata for _ in range(len(g))]
            l,h,d,e,c,n=map(sum,zip(*sample))
            draws.append((100*(h/l-1),h/l,e/d,c/n))
        for field,vs in zip(['cpu_change_pct','cpu_multiplier','dp_multiplier','energy_pct'],zip(*draws)):
            rows.append(dict(panel=label,base=r,arm=a,metric=field,low=pct(vs,.025),high=pct(vs,.975)))
    b.write('bootstrap',rows)
data={};cores={}
def run():
    old=b.oldrows()
    lines=[];changes=[];prior=[];candidates=[]
    for d in b.readall():
        t=d['tag'];z=data[t]=d['rows'];cores[t]=d['core']
        c=b.CASES[t];x=z['MP'];o=old[t]
        prior.append(dict(tag=t,status_match=int(o['F4_status']==x['status']),
          winner_match=int((o['F4_winner']or None)==x['winner']),num_maps_match=int(int(o['F4_maps'])==len(x['pairs'])),
          delta_J=energy(x)-float(o['F4_J']) if x['winner']and o['F4_J'] else None))
        line=dict(tag=t,classes=phase(t),scenes=len(c['counts']),rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],
                  ambient_C=c['ambient_C'],core=d['core'],order='-'.join(d['order']))
        for a in arms:
            v=z[a]
            line.update({a+'_'+p:h for p,h in dict(status=v['status'],J=energy(v),cpu_ms=1000*v['cpu'],dp_ms=1000*v['dp'],
                         wall_ms=1000*v['wall'],maps=len(v['pairs']),checks=v['checks'],upper_C=margin(v)).items()})
        for left,right in [('MP','A'),('A','B'),('B','C')]:
            u,v=z[left],z[right];key=left+'_'+right+'_'
            line[key+'delta_pct']=compare(u,v)
            line[key+'cpu_ratio']=v['cpu']/u['cpu']
            line[key+'same_winner']=int(u['winner']==v['winner'])
            if (u['status'],u['winner'])!=(v['status'],v['winner']):
                def winning_map(rec):
                    return rec['cert'][rec['winner']][4] if rec['winner'] else None
                def proposed(rec):
                    return {rec['cert'][p][4]for p,h in rec['pairs']}
                before,after=winning_map(u),winning_map(v)
                for name,rec in ((left,u),(right,v)):
                    for i,(p,h)in enumerate(rec['pairs'],1):
                        init,tuned=rec['cert'][p],rec['cert'][h]
                        candidates.append(dict(tag=t,comparison=left+'_'+right,arm=name,position=i,mapping=init[4],
                            init_id=p,init_J=init[1],init_ok=int(init[0]),tuned_id=h,tuned_J=tuned[1],tuned_ok=int(tuned[0]),
                            winner='initial' if p==rec['winner'] else 'tuned' if h==rec['winner'] else ''))
                changes.append(dict(tag=t,base=left,arm=right,before=u['status'],after=v['status'],base_J=energy(u),
                    arm_J=energy(v),delta_pct=compare(u,v),before_id=u['winner'],after_id=v['winner'],
                    base_map_in_arm=int(before in proposed(v)) if before else None,
                    arm_map_in_base=int(after in proposed(u)) if after else None))
        lines.append(line)
    panels0=panels()
    sums=[summary(label,ts,a) for label,ts in panels0.items() for a in arms]
    comparisons=[pair(label,ts,r,a) for label,ts in panels0.items() for r,a in
                 [('MP','A'),('A','B'),('B','C'),('MP','B'),('MP','C')]]
    b.write('summary',sums[:4]);b.write('panels',sums);b.write('comparisons',comparisons)
    b.write('paired',lines);b.write('baseline_check',prior)
    b.write('changes',changes,'tag base arm before after base_J arm_J delta_pct before_id after_id base_map_in_arm arm_map_in_base'.split())
    b.write('changed_candidates',candidates,'tag comparison arm position mapping init_id init_J init_ok tuned_id tuned_J tuned_ok winner'.split())
    bootstrap(panels0)
    print('MP vs earlier holdout',len(prior),{f:sum(1-z[f] for z in prior)for f in ('status_match','winner_match','num_maps_match')},
          'max absolute energy difference',max(abs(z['delta_J'])for z in prior if z['delta_J']is not None))
    print('all',len(lines),'status or winner differences across consecutive versions',len(changes))
if __name__=='__main__':run()

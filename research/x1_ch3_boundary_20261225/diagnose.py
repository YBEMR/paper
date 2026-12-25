"""Post-hoc analysis only. No call to Guard, Bridge or the witness search.
Replay the first rejected vector independently. Controls describe initial
timing only. They do not receive credit for complete certified schedules.
All times except where marked are in ticks of 0.1 ms. Job indices start at 0.
"""
from pathlib import Path
import sys
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study_io import b,grid,groups,records,FR
from audit import rv,history

def replay(j,u,entry,dur):
    free=[0,0]
    last=[None,None]
    clocks=list(entry)
    busy=set()
    plan=[]
    for i,(_,k,due,_,ready) in enumerate(j):
        f=u[i]
        d=int(f>=8)
        change=5*int(f!=clocks[d])
        size=dur[k][f]
        start=max(ready,free[d]+change)
        end=start+size
        while end in busy or (end+1) in busy:end+=1
        if end+2>due:
            return plan,dict(fail=i,task=k+1,device='DLA' if d else 'GPU',mode=f,
                blocks=last[d],free=free[d],ready=ready,wait=max(free[d]-ready,0),
                switch=change,post_delay=end-start-size,duration=size,finish=end+2,
                deadline=due,late=end+2-due)
        last[d]=i
        free[d]=end
        clocks[d]=f
        busy.update([end,end+1])
        plan.append([f,end-size,end])
    return plan,None

def alternatives(j,u,cut,fast):
    # Independent construction: the two closest class-2 jobs on each side.
    ids=[i for i,z in enumerate(j) if z[1]==1]
    gpu=[i for i,f in enumerate(u) if f<8]
    a=max(i for i in gpu if i<cut)
    z=min(i for i in gpu if i>=cut)
    base=u.copy()
    if fast:base[z]=max(u[a],u[z])
    yield 'clock' if fast else 'plain',base
    pairs={'right':[i for i in ids if i>=cut][:2],'left':[i for i in ids if i<cut][:-3:-1]}
    for side,(x,y) in pairs.items():
        if u[x]>=8>u[y]:
            v=base.copy()
            v[x],v[y]=v[y],v[x]
            yield 'swap_'+side,v
    for side,(x,y) in pairs.items():
        if u[x]>=8:
            v=base.copy()
            v[x]=base[z] if fast else u[a if side=='left' else z]
            yield 'move_'+side,v

def diffs(u,v):
    return '|'.join(f'{i}={x}>{y}' for i,(x,y) in enumerate(zip(u,v,strict=True)) if x!=y)

def investigate(q,row,wit,detail):
    t=q['tag']
    g=q['arms']['Guard']
    r=q['arms']['Bridge']
    c=grid[t]
    key=(c['plant'],c['ambient_C'],None)
    j,H=rv.calendar(c)
    _,_,_,cl,_=history(key,c['history_period'],c['entry_clock'],80)
    dur=rv.physics(key)[4].tolist()
    tasks=j.tolist()
    entry=cl.tolist() if hasattr(cl,'tolist') else list(cl)
    cut=sum(c['counts'][0])
    log=r['join']
    u=log['source']
    def test(v):return replay(tasks,v,entry,dur)
    orig,err=test(u)
    assert err is not None and err['fail']>=cut and err['blocks']<cut
    assert err['wait']>0 and err['post_delay']==0
    # Is this path feasible if either scene starts alone, without carried work?
    for seg,part in ((tasks[:cut],u[:cut]),(tasks[cut:],u[cut:])):
        lift=(seg[0][0]//10000)*10000
        local=[[a-lift,k,d-lift,s-lift,e-lift]for a,k,d,s,e in seg]
        assert replay(local,part,entry,dur)[1] is None
    # Complete single-entry change test. A change later than the first
    # violation cannot repair that prefix, given the release-order replay.
    single=[]
    for idx in range(err['fail']+1):
        v=u.copy()
        for f in range(12):
            if f==u[idx]:continue
            v[idx]=f
            if test(v)[1] is None:single.append(diffs(u,v))
    flags={};passed={};iters=[];picked=None
    for fast in (False,True):
        label='bridge' if fast else 'local'
        hit=[]
        for op,v in alternatives(tasks,u,cut,fast):
            p,bad=test(v)
            if not bad:
                hit.append(op)
                if fast:passed[op]=(v,p)
            detail.append(dict(tag=t,clocks=label,operation=op,edits=diffs(u,v),
                timing_ok=int(not bad),first_fail=bad['fail'] if bad else None,
                late=bad['late'] if bad else None))
            if fast and v!=u and picked is None and g['checks']+len(iters)<384:
                iters.append(op)
                if not bad:picked=op
        flags[label+'_ok']='|'.join(hit)
    assert iters==log['tried'] and picked==log['chosen']
    result=dict(tag=t,old_source=row['old_source'],a=c['counts'][0][0],b=c['counts'][1][0],
                path='|'.join(map(str,log['path'])),guard_checks=g['checks'],**err,
                singles=len(single),single_edits='|'.join(single),**flags,op=picked,trials=len(iters),
                changes=None,device_changes=None,first_slack=None,min_slack=None,
                moved_alone_fail=None,moved_alone_late=None,witness_mapping_diff=None,
                winner_J=row['J'],winner_upper_C=row['upper_C'],winner=row['winner'])
    if picked:
        v,p=passed[picked]
        assert p==q['plans'][r['initial'][0]]
        assert r['winner'] and len(r['after'])==1
        i=err['fail']
        result.update(changes=diffs(u,v),device_changes=sum((f<8)!=(h<8)for f,h in zip(u,v)),
                      first_slack=tasks[i][2]-p[i][2]-2,
                      min_slack=min(task[2]-z[2]-2 for task,z in zip(tasks,p)))
        if picked.startswith('move'):
            v0=dict(alternatives(tasks,u,cut,False))[picked]
            bad=test(v0)[1]
            if bad:result.update(moved_alone_fail=bad['fail'],moved_alone_late=bad['late'])
        if wit:
            result['witness_mapping_diff']=sum((f<8)!=(z[0]<8)for f,z in zip(v,wit['plan'],strict=True))
    else:assert not r['initial']
    return result

def main():
    gridrows={r['tag']:r for r in b.read_csv(b.T/'grid.csv')}
    wit={v['tag']:v for v in records(FR/'tables/mesh_witnesses.jsonl.xz')}
    rows=[]; detail=[]
    for dest,_,tags in groups():
        for t,q in zip(tags,records(dest),strict=True):
            if q['arms']['Guard']['status']!='timing':continue
            rows.append(investigate(q,gridrows[t],wit.get(t),detail))
    misses=[r for r in rows if r['old_source']=='witness_only']
    assert len(misses)==21 and len(rows)==29
    b.write('misses21.csv',misses)
    b.write('trigger29.csv',rows)
    b.write('controls.csv',detail)
    print(Counter((r['old_source'],r['op'],r['singles'])for r in rows))

if __name__=='__main__':main()

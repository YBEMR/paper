"""Post-hoc inspection of Exact's initial plans. No changes to the two solvers or their outcomes."""
import sys,os,json,lzma
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['PAIR']]
from pack_pair import *
import pairdata as d
sys.path[:0]=[str(d.entry.parent),os.environ['X1_LIBS']]
import standalone as st
import candidate as block
import numpy as np
import additive,time
def reconstruct(c,new):
    block.enable(new)
    dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    local=st.local
    retain=local.retain;scheduled=[];admitted=[];menus=[];maps=[]
    for n in map(tuple,c['counts']):
        j,H,ix,_=local.context(n,dl,tail)
        tested=set()
        def track(legal,unique,budget):
            tested.update(r[-1]for r in legal)
            return retain(legal,unique,budget)
        local.retain=track
        try:m=local.exact_menu(n,dl,tail)
        finally:local.retain=retain
        md={q:local.modes(j,ix,q)for q in m}
        if len(c['counts'])>2:
            distinct={}
            for q in m:distinct.setdefault((q[:2+len(n)],md[q].tobytes()),q)
            m=list(distinct.values())
        menus.append(m);maps.append(md)
        chosen={md[q].tobytes()for q in m}
        scheduled.append(tested|chosen);admitted.append(chosen)
    h=st.select(None,None,menus,maps,None)[1]['local_hash']
    return h,scheduled,admitted,menus,maps
def replay_prefixes(c,menus,maps,row):
    # Re-run only the original combination screen and observe its actual retained paths.
    assert len(c['counts'][0])==2 and c['ambient_C']==35 and row['status']=='timing'
    plant,entry,ini,history,j,H=st.formal.setup(c)
    snapshots=[]
    top=additive.diverse_top
    def track(children,width):
        result=top(children,width)
        snapshots.append({v[1]for v in result})
        return result
    additive.diverse_top=track
    try:
        pool,info=st.TablePolicy().map_candidates(menus,maps,j,H,entry,plant,ini,c,20,time.perf_counter()+600)
    finally:additive.diverse_top=top
    assert not pool and info['screen_attempts']==row['checks']==384 and len(snapshots)==len(menus)
    return snapshots
def explain(d):
    t=d['tag'];c=cases[t];a,b=(d['data'][m]['row']for m in ('Exact','Hybrid'))
    old,_,kept0,_,_=reconstruct(c,False)
    new,before,after,menus,maps=reconstruct(c,True)
    snapshots=replay_prefixes(c,menus,maps,b)
    assert old==a['menu_hash']and new==b['menu_hash']
    device=[{(np.frombuffer(v,dtype=np.int64)>=8).tobytes()for v in chosen}for chosen in after]
    plans=d['plans'];rows=[]
    for h in a['initial']:
        modes=np.asarray(plans[h][0],dtype=np.int64)
        seq=np.split(modes,np.cumsum(list(map(sum,c['counts'])))[:-1])
        assert all(u.tobytes()in v for u,v in zip(seq,kept0))
        loss=[];ranked=[];absent=[];lost_map=[]
        for i,u in enumerate(seq):
            if u.tobytes() not in after[i]:
                loss.append(i+1)
                (ranked if u.tobytes() in before[i]else absent).append(i+1)
            if (u>=8).tobytes()not in device[i]:lost_map.append(i+1)
        drop=''
        if not loss:
            target=[]
            for u,m,md in zip(seq,menus,maps):
                ids=[j for j,q in enumerate(m)if md[q].tobytes()==u.tobytes()]
                assert len(ids)==1
                target.append(ids[0])
            drop=next(i for i,kept in enumerate(snapshots,1)if tuple(target[:i])not in kept)
        as_text=lambda x:'|'.join(map(str,x))
        rows.append(dict(tag=t,scenes=len(seq),Hybrid=b['status'],checks=b['checks'],seed=h,
              available=int(not loss),first_pruned=drop,present_before_keep=int(not absent),same_devices=int(not lost_map),
              filtered_segments=as_text(ranked),absent_segments=as_text(absent),missing_mapping=as_text(lost_map)))
    assert rows
    return rows
if __name__=='__main__':
    k=int(sys.argv[1])
    if k==4:st.local.platform_four.activate('central')
    r=read(out/'changed.csv')
    wanted={x['tag']for x in r if x['transition']=='lost'and dim(x['tag'])==k}
    allrows=[]
    for f,ids in batches():
        if not wanted.intersection(ids):continue
        with lzma.open(f)as inp:
            for t,b in zip(ids,inp,strict=True):
                if t in wanted:allrows+=explain(json.loads(b))
    assert {x['tag']for x in allrows}==wanted
    (S/f'loss{k}.json').write_text(canon(allrows))
    if k==4:
        rows=json.loads((S/'loss2.json').read_text())+allrows
        if rows:
            write(out/'lost_seeds.csv',rows)
            by=[]
            for t in sorted({x['tag']for x in rows}):
                q=[x for x in rows if x['tag']==t]
                by.append(dict(tag=t,scenes=q[0]['scenes'],seeds=len(q),Hybrid=q[0]['Hybrid'],checks=q[0]['checks'],
                    first_pruned='|'.join(str(i)for i in sorted({x['first_pruned']for x in q if x['available']})),
                    before_last=sum(x['available']and x['first_pruned']<x['scenes']for x in q),
                    **{m:sum(x[m]for x in q) for m in ['available','present_before_keep','same_devices']}))
            write(out/'lost_inputs.csv',by)
            print('Lost cases',len(by),'old initial plans',len(rows))

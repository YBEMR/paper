"""Diagnostic 49 x 49 grid at 120/s and 19 ms. Guard unchanged.
If a timing failure follows a successful empty-menu repair, try interchanging
the two flexible requests nearest the junction in the repaired segment.
Keep the original failure, the optional trial and external witnesses separate.
"""
from pathlib import Path
from functools import lru_cache
from collections import Counter
import sys,json,lzma,gzip,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b
proto=b.origin.read(b.P/'cases.json')['N2_120_19_25']
grid={f'B_{i}_{k}':dict(proto,id=f'B_{i}_{k}',counts=[[i,120-i],[k,120-k]])
      for i in range(36,85) for k in range(36,85)}

def swap(c,r):
    s=method.s
    np=s.np
    plant,cl,ini,_,j,H=s.formal.setup(c)
    menu=[]
    for n in map(tuple,c['counts']):
        jobs=s.local.context(n,190,400)[0]
        count=s.single_class_counts(jobs,s.px.dur)
        op=s.Rule(levels=(8500,9000,9500,10000),keep=3,unique=0).active(2)
        m=s.menu_once(n,190,400,op)
        if not m:m=method.rescue(n,190,400,count)[0]
        assert len(m)==1
        menu.append(m[0])
    mode=np.concatenate([s.assignment(z,s.x.release_index(z),q)for z,q in zip(np.split(j,2),menu)])
    p,ok=s.cm.replay(j,mode,H,cl)
    assert not ok and r['checks']==1
    failed=int(np.flatnonzero(p[:,2]==0)[0])
    repaired={tuple(v['n'])for v in r['patch'] if v['chosen']}
    for side,n in enumerate(c['counts']):
        if tuple(n) not in repaired:continue
        ids=np.flatnonzero((j[:,1]==1)&(j[:,0]//10000==side))
        a,d=ids[-2:] if side==0 else ids[:2]
        if mode[a]==mode[d]:continue
        v=mode.copy()
        v[a],v[d]=v[d],v[a]
        p,ok=s.cm.replay(j,v,H,cl)
        if not ok:continue
        s.cm.validate(j,p,H,cl)
        L=s.cm.ledger(j,p,H,cl)
        z,tr=s.cm.evaluate(c['plant'],L,ini)
        q=s.st.compact(j,p,H,cl,L,tr*plant.beta,rule='Exact')
        s.cm.validate(j,q,H,cl)
        assert np.array_equal(p[:,0]>=8,q[:,0]>=8)
        w,_=s.cm.evaluate(c['plant'],s.cm.ledger(j,q,H,cl),ini)
        return dict(indices=[int(a),int(d)],first_failure=failed,initial=p,after=q,
                    initial_J=z['J'],after_J=w['J'],initial_safe=z['safe'],after_safe=w['safe'])
    return None

def solve(t):
    c=grid[t]
    row,plans,cert=method.solve(c,'Guard')
    result=dict(tag=t,group='mesh',limit=80,arms={'Guard':row},plans=plans,cert=cert,swap=None)
    if row['status']=='timing' and row['patch'] and row['menu']==[1,1]:
        result['swap']=swap(c,row)
    return json.dumps(result,allow_nan=False,separators=(',',':'),default=method.cm.serial).encode()

def chunks():
    tags=sorted(grid)
    for i in range(0,len(tags),343):
        yield b.P/'raw'/f'mesh_{1+i//343:02d}.jsonl.xz',tags[i:i+343]

def execute(n):
    run.warm(2)
    with mp.get_context('fork').Pool(n)as pool:
        for target,tags in chunks():
            assert not target.exists()
            temp=target.with_suffix('.tmp')
            with lzma.open(temp,'wb',preset=4)as out:
                for data in pool.imap(solve,tags,chunksize=4):
                    out.write(data+b'\n')
            temp.replace(target)
            print(target.name,target.stat().st_size,flush=True)

def witness(j,dur):
    # Independent existence test only. This backtracking search is not part
    # of Guard or its CPU time. No infeasibility is inferred if this fails.
    tasks=j.tolist()
    @lru_cache(None)
    def visit(i,g,d):
        if i==len(tasks):return ()
        _,k,due,_,ready=tasks[i]
        for f,prev,other in ([(11,d,g),(7,g,d)] if k else [(7,g,d)]):
            length=int(dur[k,f])
            start=max(ready,prev)
            if abs(start+length-other)<2:start=other+2-length
            end=start+length
            if end+2>due:continue
            tail=visit(i+1,end,d) if f==7 else visit(i+1,g,end)
            if tail is not None:return ((f,start,end),)+tail
        return None
    return visit(0,5,0)

def verify():
    import audit as a,summary
    from audit import rv,np
    a.cases.update(grid)
    rows=[];external=[];cache={};key=(proto['plant'],35,None)
    _,_,_,cl,ini=a.history(key,proto['history_period'],proto['entry_clock'],80)
    dur=rv.physics(key)[4]
    assert list(cl)==[6,11]
    staged=b.D/'mesh_check.gz'
    b.D.mkdir(parents=True,exist_ok=True)
    old={(c['counts'][0][0],c['counts'][1][0]):t for t,c in b.origin.read(b.P/'cases.json').items()
         if c['deadline_ms']==19 and len(c['counts'][0])==2}
    prior={j[2]:j for j in b.origin.read(b.P/'jobs.json') if j[3]==800 and j[2]in old.values()}
    for path,tags in chunks():
        with lzma.open(path,'rb')as stream:
            for t,data in zip(tags,stream,strict=True):
                q=json.loads(data)
                assert q['tag']==t
                r=q['arms']['Guard'];c=grid[t]
                staged.write_bytes(gzip.compress(data,compresslevel=1,mtime=0))
                a.check(staged,cache)
                lo,step=summary.relaxed(c)
                j,H=rv.calendar(c)
                a0,k0=(n[0]for n in c['counts'])
                previous=old.get((a0,k0))
                if previous:
                    v=b.load(prior[previous])['arms']['Guard']
                    assert r['status']==v['status'] and r['winner']==v['winner']
                def replay(p):
                    p=np.asarray(p)
                    dt,codes,_=rv.ledger(j,p,H,cl,key)
                    J,pk,up,_,_=rv.integrate(key,dt,codes,ini,80)
                    assert up<=80
                    return dict(tag=t,hash=rv.digest(p),J=J,peak=pk,upper=up)
                res='Guard' if r['winner'] else ('unknown' if lo else 'infeasible_relaxed')
                alternative=None;ids=None
                if q['swap']:
                    sw=q['swap'];ids=sw['indices']
                    assert r['status']=='timing' and not r['winner']
                    ev=[]
                    for field in ('initial','after'):
                        z=replay(sw[field])
                        assert sw[field+'_safe'] and abs(z['J']-sw[field+'_J'])<1e-6
                        ev.append(z)
                    alternative=min(ev,key=lambda z:z['J'])
                    res='swap'
                if res=='unknown':
                    p=witness(j,dur)
                    if p:
                        alternative=replay(p)
                        external.append(dict(alternative,plan=p))
                        res='witness_only'
                assert lo or res=='infeasible_relaxed'
                rows.append(dict(tag=t,first_count=a0,second_count=k0,prior_tag=previous,relaxed=lo,
                         guard=r['status'],winner=r['winner'],repair_calls=len(r['patch']),
                         repair_menu=r['menu'],resolution=res,swapped_indices=ids,
                         guard_J=q['cert'].get(r['winner'],{}).get('J'),
                         other_J=alternative['J'] if alternative else None,
                         other_upper=alternative['upper'] if alternative else None))
        print(path.name,len(cache),flush=True)
    b.write('mesh.csv',rows)
    b.write('mesh_audit.csv.xz',[cache[h]for h in sorted(cache)])
    with lzma.open(b.T/'mesh_witnesses.jsonl.xz','wt')as out:
        for row in external:out.write(json.dumps(row,separators=(',',':'))+'\n')
    print('mesh',len(rows),Counter(row['resolution']for row in rows),max(v['error_J']for v in cache.values()))

if __name__=='__main__':
    b.check()
    if sys.argv[1]=='solve':
        import method,run
        execute(int(sys.argv[2]))
    elif sys.argv[1]=='audit':verify()
    else:raise ValueError()

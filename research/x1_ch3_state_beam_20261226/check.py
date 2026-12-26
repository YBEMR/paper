"""Independently reconstruct jobs, device timings, electrothermal ledger, and verified winners."""
import sys,os,json,csv,lzma,hashlib,collections,time,multiprocessing as mp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import P,Z,ROOT,raw,tab,arms,key,cases,queue,order,read,write,group,family,widths,manifest,S
from pack import batches
from audit_probe import entry,electro,rv,np,audit
assert all(k not in sys.modules for k in ('standalone','unified','state_search','modes'))
assert (ROOT/'manifest.json').read_text()==manifest()
prior={(x['tag'],x['arm']):x for x in read(P/'tables/calls.csv')+read(P/'tables/extra_calls.csv')}
old={(x['tag'],x['arm']):x for x in read(Z/'tables/calls.csv')}

def anchors(t,a,c):
    if a not in ('Sequential','Unified'):return []
    rows=[]
    if (t,a) in prior: rows.append(prior[t,a])
    if (c['id'],a) in old:rows.append(old[c['id'],a])
    if a=='Unified' and group(t) in ('hot128','hot144'):
        rows.append(prior['a8-'+group(t)[3:]+'-40_'+t[-2:],a])
    if a=='Unified'and group(t)=='hot160':
        rows.append(prior[c['id'],a])
    return rows

def inspect_record(r):
    t=r['tag'];c=cases[t];o=r['cert'];rs=r['rows'];plans=r['plans']
    assert r['key']==key(c) and list(rs)==order(t) and set(rs)==set(arms)
    k=(c['plant'],c['ambient_C'],None);cap=c['limit_C']
    pk0,up0,inlet,cl,ini=entry(*k[:2],c['history_period'],cap,c['entry_clock'])
    j,H=rv.calendar(c);jobs=rv.digest(j)
    assert set(plans)==set(o)=={h for v in rs.values()for h in v['initial']+v['after']}
    assert len({(str(v.get('menu_hash')),tuple(v['menu'])) for v in rs.values()})==1
    err=0.;links=0;result=[];evidence=[]
    for h,z in sorted(o.items()):
        plan=np.array(plans[h])
        assert h==rv.digest(plan) and z['mapping']==hashlib.sha256((plan[:,0]>=8).tobytes()).hexdigest()
        dt,codes,sw=rv.ledger(j,plan,H,cl,k)
        J,pk,ref,ok=electro(k,dt,codes,ini,cap)
        err=max(err,abs(J-z['J']))
        assert err<1.e-6 and abs(z['ref']-ref)<1e-6 and z['safe']==ok and z['sw']==sw and not z['unc']
        if ok:assert z['upper']<=cap and abs(pk-z['peak'])<1.e-6
        evidence.append([t,h,int(ok),J,ref,pk,sw,abs(J-z['J'])])
    def win(hs):
        return min((h for h in hs if o[h]['safe']),key=lambda h:(o[h]['J'],h),default=None)
    def val(h,w='J'):return o[h][w] if h else ''
    for a in arms:
        v=rs[a];w=v['winner'];initial=v['initial'];after=v['after'];hs=initial+after
        assert v['jobs']==jobs and 0<v['cpu']<600 and 0<v['wall']<600
        assert abs(v['inlet']-inlet)<1e-6 and abs(v['past']-pk0)<1e-6
        b=int(a[5:])if a.startswith(('Fixed','State'))else 4 if a=='Unified'else 1
        assert len(initial)==len(after)<=min(4,b)
        assert len({o[h]['mapping']for h in initial})==len(initial)
        assert all(o[h]['mapping']==o[q]['mapping'] for h,q in zip(initial,after))
        assert win(hs)==w and (w is not None)==(v['status']=='ok')
        if 'proof'in v:audit.check_demand(v['proof'],c,k,j)
        n=v['checks'];prefix=v.get('partial',v.get('prefix_tests',n)-n)
        assert 0<=prefix+n<=384 and n>=len(initial)
        if 'levels'in v:
            levels=v['levels']
            assert len(levels)<=len(c['counts']) and sum(x[0]for x in levels)==v['scored']
            assert sum(x[1] for x in levels)+v.get('retried',0)==prefix+n
            prev=1
            for i,(count,tried,passed)in enumerate(levels):
                limit=b if i+1<len(c['counts'])else min(4,b)
                assert 0<=passed<=tried<=count<=8*prev and passed<=limit
                prev=passed
            if v.get('choice'):
                assert len(levels)==len(c['counts']) and len(initial)==len(v['choice'])==prev
                assert all(len(path)==len(levels)for path in v['choice'])
                e=[round(x,10)for x in v['estimated_J']]
                assert e==sorted(e)
        if a=='Independent':assert n<=2 and not prefix
        refs=anchors(t,a,c)
        for oldrow in refs:
            assert oldrow['status']==v['status'] and oldrow['winner']==(w or '')
            if w:assert abs(val(w)-float(oldrow['J']))<1e-7
        links+=len(refs)
        first=win(initial[:1]+after[:1]);best0=win(initial)
        result.append(dict(tag=t,group=group(t),family=family(t),arm=a,status=v['status'],J=val(w),
          cpu_ms=v['cpu']*1000,wall_ms=v['wall']*1000,screen_ms=v.get('screen_s',0)*1000 if 'screen_s'in v else '',
          first_J=val(first),before_DP_J=val(best0),peak_C=val(w,'peak'),upper_C=val(w,'upper'),paths=len(initial),
          checks=n,partial=prefix,scored=v.get('scored',''),capped=v.get('capped',0),
          retry=v.get('retried',int('boost_at'in v)),first_seed=initial[0]if initial else '',first=first or '',
          winner=w or '',mapping=val(w,'mapping'),seeds=' '.join(initial),unsafe=sum(not o[h]['safe']for h in set(hs)),
          predicted=v.get('estimated_J',[''])[0],front_J=val(initial[0]if initial else None),historical=len(refs)))
    return result,dict(tag=t,distinct_plans=len(o),max_error=err,historical_links=links),evidence

def check_batch(pair):
    f,tags=pair
    results=[];counts=[];plans=[]
    if '--watch'in sys.argv:
        while not f.is_file():time.sleep(2)
    with lzma.open(f,'rt')as stream:
        for tag,line in zip(tags,stream,strict=True):
            r=json.loads(line);assert r['tag']==tag
            try:a,b,c=inspect_record(r)
            except Exception:print('FAIL',tag,f,flush=True);raise
            results.extend(a);counts.append(b);plans.extend(c)
    return results,counts,plans

def main():
    tab.mkdir(parents=True,exist_ok=True)
    seen={};meta=[];a=[];b=[];e=[]
    parts=list(batches());idx={t:i//10 for i,t in enumerate(queue())}
    if '--quick'in sys.argv:
        for pair in parts[:2]:print('SMOKE',len(check_batch(pair)[0]))
        return
    count=2 if '--watch'in sys.argv else 9
    with mp.get_context('fork').Pool(min(count,len(os.sched_getaffinity(0))))as pool:
        for i,(x,y,z)in enumerate(pool.imap(check_batch,parts,chunksize=1),1):
            a+=x;b+=y;e+=z
            if i%5==0:print(i,len(a),len(e),flush=True)
    assert set(raw.glob('*.xz'))=={x for x,_ in parts}
    assert len(b)==950 and len(a)==12350
    index={(v['tag'],v['arm']):v for v in a}
    for t,c in cases.items():
        k=key(c);u=seen.setdefault(k,t)
        for arm in arms:
            x,y=index[t,arm],index[u,arm]
            for field in ['J','status','seeds','winner','checks','first']:assert x[field]==y[field]
        meta.append(dict(tag=t,unique_tag=u,family=family(t),group=group(t),number=int(t[-2:]),input_hash=k,
          n=len(c['counts']),ambient=c['ambient_C'],deadline=c['deadline_ms'],counts=json.dumps(c['counts'],separators=(',',':')),
          shard=idx[t]))
    assert len(seen)==946
    write(tab/'inputs.csv',meta)
    write(tab/'checks.csv',sorted(b,key=lambda x:x['tag']))
    with lzma.open(tab/'ledger.csv.xz','wt',preset=3)as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('tag hash safe energy_J ref_J sampled_peak_C switches abs_error_J'.split());w.writerows(e)
    with lzma.open(tab/'calls.csv.xz','wt',preset=3)as f:
        w=csv.DictWriter(f,list(a[0]),lineterminator='\n');w.writeheader();w.writerows(a)
    print('PASS',len(seen),len(a),len(e),max(q['max_error']for q in b),sum(q['historical_links']for q in b))
if __name__=='__main__':main()

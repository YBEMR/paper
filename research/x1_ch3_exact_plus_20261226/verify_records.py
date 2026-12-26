"""Independently replay every stored event list, with no solver modules imported."""
import sys,os,time,gzip,lzma,multiprocessing as mp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import *
def unpack(x):
    return {h:list(zip(*v))for h,v in x.items()}


sys.path.insert(0,os.environ['OLD'])
# Upstream audit imports its own design.py from OLD.
assert Path(sys.modules.pop("design").__file__).parent==H
import audit as base
from audit import rv,np
assert all(x not in sys.modules for x in ('standalone','unified','state_search','modes'))
assert (root/'order.json').read_text()==dispatch()
old={x['tag']:x for x in read(Z/'tables/inputs.csv')if x['tag']in main}
def tracetemps(t,method,k,j,p,H,cl,ini):
    dt,codes,_=rv.ledger(j,p,H,cl,k)
    now=0;z=np.r_[ini,1.,0.];nxt=0
    for step,code in zip(dt,codes):
        dur=int(step)
        while nxt<=now+dur:
            s=z if nxt==now else rv.transition(k,int(code),nxt-now)[0]@z
            yield dict(tag=t,arm=method,ms=nxt/10,hot_C=max(s[rv.OBS])+35,gpu_C=s[1]+35,npu_C=s[2]+35,J=s[9])
            nxt+=100
        z=rv.transition(k,int(code),dur)[0]@z
        now+=dur
    assert now==H
def labels(c,n,k):
    """Independent Python implementation, storing the complete path in each state."""
    jobs,h=rv.calendar(dict(c,counts=[n]));dur=rv.physics(k)[4]
    beam=[(5,5,())];edges=0
    for i,job in enumerate(jobs):
        _,kind,due,_,ready=map(int,job)
        choices=[]
        for g,d,path in beam:
            for mode in (7,11):
                edges+=1
                done=max(ready,g if mode==7 else d)+int(dur[kind,mode])
                if done+2<=due:
                    choices.append((done if mode==7 else g,done if mode==11 else d,path+(mode,)))
        beam=[]
        for x in sorted(choices,key=lambda z:(max(z[0],z[1]),z[0],z[1])):
            if not any(a<=x[0] and b<=x[1] for a,b,_ in beam):beam.append(x)
            if len(beam)==2:break
        if not beam:break
    result=dict(n=n,edges=edges,depth=i+1,proposed=len(beam),kept=[],hashes=[])
    # An occupied postprocessing interval forces a later completion even on an otherwise free GPU/NPU.
    for idx,(_,_,path)in enumerate(beam):
        free={7:5,11:5};taken=set();quota=[0]*len(n)
        for job,m in zip(jobs,path,strict=True):
            _,kind,due,_,ready=map(int,job)
            done=max(ready,free[m])+int(dur[kind,m])
            while not taken.isdisjoint((done,done+1)):done+=1
            if done+2>due:break
            free[m]=done;taken.update((done,done+1));quota[kind]+=int(m==11)
        else:
            result['kept'].append([7,11,*quota,-1-idx,*([0]*(len(n)-1)),*n])
            result['hashes'].append(rv.digest(path))
    return result
def invariant(a,b):
    """Same menu, all initial and tuned schedules, certificates, and exact winner."""
    skip={'cpu','wall','stage_s','menu','prefix'}
    def norm(rec):
        return ({k:v for k,v in rec['row'].items()if k not in skip},rec['cert'],
                {k:v for k,v in rec.get('receipt',{}).items()if k not in ('wall_s','tag')})
    return norm(a)==norm(b)
def check_plus(t,data,c,k):
    rec=data['ExactPlus']['row'];old=data['Exact']['row'];logs=rec.get('prefix',[])
    assert bool(logs)==(old['status']=='empty'),(t,old['status'],logs)
    if logs:
        assert len(old['layers'])<len(c['counts'])
        first=len(old['layers'])
        assert c['counts'][first]==logs[0]['n']
        assert len({tuple(z['n'])for z in logs})==len(logs)
        for z in logs:
            assert z['n'] in c['counts'] and labels(c,z['n'],k)==z,(t,z)
            assert all(size==len(z['kept'])for n,size in zip(c['counts'],rec['menu'])if n==z['n'])
    for base,p in plus.items():
        if base not in data:continue
        r=data[p]['row']
        assert r.get('prefix',[])==logs and r.get('menu',[])==rec.get('menu',[])
        if not logs:assert invariant(data[base],data[p]),(t,p,'unexpected change')
        if data[base]['row']['winner']:assert data[base]['row']['winner']==r['winner']

def inspect(t,d):
    assert t==d['tag'] and d['key']==key(cases[t])
    data=d['data'];plans=unpack(d['plans'])
    assert set(data)==set(paired(t))
    c=cases[t];k=(c['plant'],c['ambient_C'],c.get('profile'));j,H=rv.calendar(c);cap=c['limit_C']
    pk0,up0,inlet,cl,ini=base.history(k,c['history_period'],c['entry_clock'],cap)
    assert up0<=cap
    jobs=rv.digest(j);cache={};rows=[];tr=[];proofs=set();errors=[]
    if t in main:
        assert old[t]['input_key']==key(c) and old[t]['jobs']==jobs and int(old[t]['requests'])==len(j)
        assert abs(inlet-float(old[t]['inlet_C']))<1e-6
        if old[t]['proof']:proofs.update(old[t]['proof'].split('|'))
    check_plus(t,data,c,k)
    for a,o in data.items():
        r=o['row'];cert=o['cert'];w=r['winner'];s=r['status']
        assert r['jobs']==jobs and 0<float(r['cpu'])<600 and 0<float(r['wall'])<600
        assert abs(r['inlet']-inlet)<1e-6 and abs(r['past']-pk0)<1e-6
        assert 0<=r['checks']+r.get('partial',0)<=384
        if 'proof'in r:proofs.add(base.check_demand(r['proof'],c,k,j))
        empty_at=''
        target=role[a]
        if target=='Exact' and s=='empty':
            assert not r['checks'] and len(r['layers'])<len(c['counts']) and all(r['layers'])
            empty_at=len(r['layers'])+1
        if target in arms(t):
            assert r.get('menu_hash')==data[family[a]]['row'].get('menu_hash')
            if s!='proof':
                b=o['receipt']
                assert b['tag']=='EF_'+t+'_'+a and b['certs']==len(cert)
                for x,y in [('winner','winner'),('seeds','initial'),('picks','picks'),('tuned','after'),('jobs_hash','jobs'),('local_hash','menu_hash')]:
                    assert b[x]==r[y]
                assert (b['status']=='safe')==bool(w) and (not w or b['J']==cert[w]['J'])
                assert r['route']==('G-table' if target=='Exact' else target)
            if target=='Independent':assert r['checks']<=1
        assert len(r['initial'])<={'Independent':1}.get(target,20)
        assert set(cert)==set(r['initial']+r['after'])
        picked=r.get('picks',r['initial'])
        assert set(picked)<=set(r['initial'])and len(picked)==len(r['after'])<=4
        assert all(cert[x]['mapping']==cert[y]['mapping']for x,y in zip(picked,r['after']))
        for h,z in cert.items():
            if h not in cache:
                x=np.asarray(plans[h])
                assert rv.digest(x)==h
                m=hashlib.sha256((x[:,0]>=8).tobytes()).hexdigest()
                dt,codes,sw=rv.ledger(j,x,H,cl,k)
                J,pk,up,ref,splits=rv.integrate(k,dt,codes,ini,cap if z['safe']else 1000)
                if not z['safe'] and pk<=cap:
                    try:rv.integrate(k,dt,codes,ini,cap)
                    except ValueError as exc:assert str(exc)in ('temperature above limit','uncertified temperature')
                    else:raise AssertionError(('rejection',t,h))
                cache[h]=(J,pk,up,ref,sw,m,z['safe'])
            J,pk,up,ref,sw,m,safe=cache[h]
            err=abs(J-z['J']);errors.append(err)
            assert safe==z['safe'] and m==z['mapping'] and sw==z.get('sw',z.get('switches'))
            assert err<1e-6 and abs(ref-z.get('ref',z.get('reference_J')))<1e-6
            if safe:
                assert not z['unc'] and max(z['upper'],up)<=cap
                assert max(abs(pk-z['peak']),abs(up-z['upper']))<1e-6
        assert w==min((h for h,z in cert.items()if z['safe']),key=lambda h:(cert[h]['J'],h),default=None)
        assert bool(w)==(s=='ok')
        v=cert.get(w,{})
        assert (s=='proof')==('proof'in r)
        if s!='proof':
            assert target in arms(t)
            assert s==('ok'if w else 'temperature' if cert else 'timing' if r['checks'] else 'empty')
        stage=r.get('stage_s',{})
        fv=r.get('prefix',[])
        sizes=r.get('layers',[])
        menu_n=sum(sizes) if len(sizes)==len(c['counts'])else ''
        init=min((cert[h]['J']for h in r['initial'] if cert[h]['safe']),default='')
        cheap=min(cert.values(),key=lambda z:z['J'],default={})
        rows.append(dict(tag=t,arm=a,status=s,cpu_s=r['cpu'],wall_s=r['wall'],J=v.get('J',''),peak_C=v.get('peak',''),
              upper_C=v.get('upper',''),winner=w or '',mapping=v.get('mapping',''),checks=r['checks'],partial=r.get('partial',0),
              seeds=len(r['initial']),tuned=len(picked),init_J=init,certs=len(cert),unsafe=sum(not z['safe']for z in cert.values()),
              cheap_hot=int(bool(cheap)and not cheap['safe']),core=o['core'],first_empty=empty_at,
              menu_n=menu_n,local_wall_ms=1000*stage.get('menu',0),search_wall_ms=1000*stage.get('candidate',0),
              verify_wall_ms=1000*stage.get('certificate',0),dp_wall_ms=1000*stage.get('refine',0),
              menu_hash=r.get('menu_hash',''),same_as_exact=int(invariant(data[target],o)),family=family[a],
              prefix_calls=len(fv),prefix_kept=sum(len(z['kept'])for z in fv),prefix_edges=sum(z['edges']for z in fv),
              prefix_required=int(bool(fv) and bool(w)),position=paired(t).index(a)))
        if a in ['ExactPlus','PReference']and t in hset and t.endswith('_01')and w:
            x=list(tracetemps(t,a,k,j,np.array(plans[w]),H,cl,ini))
            assert abs(x[-1]['J']-v['J'])<1e-6
            tr.extend(x)
    assert set(cache)==set(plans)
    assert not(proofs and any(r['winner'] for r in rows))
    return rows,dict(tag=t,input_key=key(c),jobs=jobs,requests=len(j),horizon_ticks=H,inlet_C=inlet,ambient_C=c['ambient_C'],
                     plans=len(cache),max_J_error=max(errors or [0.]),proof='|'.join(sorted(proofs))),tr
def one(batch):
    f,ts=batch
    result=[inspect(t,b)for t,b in expand(batch)]
    print('PASS',f.name,len(result),flush=True)
    return result
if __name__=='__main__':
    out.mkdir(exist_ok=True,parents=True)
    q=list(batches())
    with mp.Pool(int(os.getenv('AUDIT_WORKERS','6')))as workers:chunks=workers.map(one,q,chunksize=1)
    rows=[];evidence=[];tr=[]
    for batch in chunks:
        for r,b,x in batch:rows+=r;evidence.append(b);tr+=x
    assert len(evidence)==2300 and len(rows)==9750 and {x['tag']for x in evidence}==set(cases)
    write(out/'calls.csv',rows);write(out/'inputs.csv',evidence);write(out/'traces.csv',tr)
    print('VERIFIED',len(rows),sum(x['plans']for x in evidence),max(x['max_J_error']for x in evidence),
          collections.Counter(x['arm']for x in rows if x['same_as_exact']))

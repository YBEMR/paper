"""Independent electrothermal audit, no scheduling code imported."""
import os,sys,csv,lzma,time,io,multiprocessing as mp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as rec
import follow_records as more
from follow import *
sys.path.insert(0,os.environ['OLD'])
assert Path(sys.modules.pop("design").__file__).parent==H
import audit as base
from audit import rv,np
assert not set(('standalone','variants','unified','candidate','modes')).intersection(sys.modules)
anchors={r['tag']:r for r in read(Z/'tables/inputs.csv') if r['tag']in main}
def core(r):
    return {k:v for k,v in r.items()if k not in ('cpu','wall','stage_s','choice')}
def audit(t,anchor,data,plans,catalog,batch):
    c=cases[t]
    k=(c['plant'],c['ambient_C'],c.get('profile'));j,H=rv.calendar(c);cap=c['limit_C']
    past,up0,inlet,cl,ini=base.history(k,c['history_period'],c['entry_clock'],cap)
    assert up0<=cap==80
    jobs=rv.digest(j);rows=[];errors=[];proofs=set()
    if t in main:
        u=anchors[t]
        assert u['input_key']==key(c)and u['jobs']==jobs and int(u['requests'])==len(j)
        assert abs(inlet-float(u['inlet_C']))<1e-6
        if u['proof']:proofs.update(u['proof'].split('|'))
    for h,z in catalog.items():
        x=np.asarray(plans[h]).T.copy()
        assert rv.digest(x)==h and x.shape==(len(j),3)
        m=hashlib.sha256((x[:,0]>=8).tobytes()).hexdigest()
        dt,codes,sw=rv.ledger(j,x,H,cl,k)
        J,pk,up,reference,splits=rv.integrate(k,dt,codes,ini,cap if z['safe']else 1000)
        if not z['safe'] and pk<=cap:
            try:rv.integrate(k,dt,codes,ini,cap)
            except ValueError as exc:assert str(exc)in ('temperature above limit','uncertified temperature')
            else:raise AssertionError(('rejection',t,h))
        err=abs(J-z['J']);errors.append(err)
        assert m==z['mapping'] and sw==z['switches']
        assert err<1e-6 and abs(reference-z['reference_J'])<1e-6
        if z['safe']:
            assert not z['unc'] and max(z['upper'],up)<=cap
            assert max(abs(pk-z['peak']),abs(up-z['upper']))<1e-6
    hashed={};masks={};rep=anchor['data'].get('ExactPlus')
    for pos,(a,o)in enumerate(data.items()):
        cfg=C[a]
        r=o['row'];cert=o['cert'];w=r['winner'];s=r['status']
        assert r['jobs']==jobs and 0<r['cpu']<600 and 0<r['wall']<600
        assert abs(r['inlet']-inlet)<1e-6 and abs(r['past']-past)<1e-6
        assert 0<=r['checks']<=(1 if cfg.independent else 384)
        if 'proof'in r:proofs.add(base.check_demand(r['proof'],c,k,j))
        if rep is not None and a in ('ExactPlus','Repeat'):
            assert core(rep['row'])==core(r) and rep['cert']==cert,(t,a,'anchor')
        if rep is not None and a in ('I_ExactPlus','R_ExactPlus'):
            old=anchor['data']['PIndependent'if cfg.independent else 'PReference']
            assert old['cert']==cert and all(old['row'][k]==r[k]for k in ('checks','initial','picks','after','winner','status')),(t,a,'control')
        if s!='proof':
            assert hashed.setdefault(cfg.menu,r['menu_hash'])==r['menu_hash']
            if cfg.menu=='Full'and rep is not None:assert rep['row']['menu_hash']==r['menu_hash']
            if cfg.menu=='Prefix':assert not r['prefix']
        init=r['initial'];picks=r['picks'];after=r['after']
        assert set(cert)==set(init+after) and set(picks)<=set(init)
        assert len(init)<=(1 if cfg.independent else 20)
        assert len(picks)==len(after)<=cfg.width
        assert len({cert[h]['mapping']for h in picks})==len(picks)
        if cfg.select=='First':assert init==picks
        if cfg.select=='None':assert not after
        if cfg.select=='J':
            safe=[h for h in init if cert[h]['safe']]
            order=sorted(safe,key=lambda h:(cert[h]['J'],h))or sorted(init,key=lambda h:(cert[h]['peak'],cert[h]['J'],h))
            chosen=[];used=set()
            for h in order:
                if cert[h]['mapping']not in used:used.add(cert[h]['mapping']);chosen.append(h)
            assert picks==chosen[:4]
        assert all(cert[x]['mapping']==cert[y]['mapping']for x,y in zip(picks,after))
        assert w==min((h for h,z in cert.items()if z['safe']),key=lambda h:(cert[h]['J'],h),default=None)
        assert bool(w)==(s=='ok') and (s=='proof')==('proof'in r)
        if s!='proof':assert s==('ok'if w else 'temperature'if cert else 'timing'if r['checks']else 'empty')
        for h,y in zip(picks,after):assert masks.setdefault((h,cfg.dp),y)==y
        v=cert.get(w,{})
        stage=r.get('stage_s',{})
        init_j=min((cert[h]['J']for h in init if cert[h]['safe']),default='')
        if init_j!='':assert v['J']<=init_j+1e-8
        rows.append(dict(tag=t,arm=a,batch=batch,core=o['core'],position=pos,status=s,cpu_s=r['cpu'],wall_s=r['wall'],
              J=v.get('J',''),peak_C=v.get('peak',''),upper_C=v.get('upper',''),winner=w or '',mapping=v.get('mapping',''),
              checks=r['checks'],seeds=len(init),tuned=len(picks),certs=len(cert),init_J=init_j,unsafe=sum(not z['safe']for z in cert.values()),
              menu_n=sum(r.get('menu',[])),supplements=len(r.get('prefix',[])),menu_hash=r.get('menu_hash',''),
              **{field+'_ms':stage.get(field,0)*1000 for field in ('menu','candidate','nomination','refine','certificate')}))
    if 'ExactPlus'in data:
        x=data['ExactPlus']['row']
        for b in ['Energy','NoDP']:assert data[b]['row']['initial']==x['initial']
        for small,large in [('One','Two'),('Two','Four'),('Four','Init'),('Local','Short')]:
            z=data[small]['row']['initial']
            assert z==data[large]['row']['initial'][:C[small].width]
        for small,large in [('One','Two'),('Two','Four')]:
            assert data[small]['row']['after']==data[large]['row']['after'][:C[small].width]
    if 'Lean'in data:
        assert data['Lean2']['row']['initial']==data['Lean']['row']['initial'][:2]
    assert not proofs or not any(r['status']=='ok'for r in rows)
    return rows,dict(tag=t,batch=batch,input_key=key(c),jobs=jobs,requests=len(j),classes=dim(t),scenes=len(c['counts']),
                rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],ambient=c['ambient_C'],inlet_C=inlet,
                plans=len(plans),max_J_error=max(errors or [0.]),proof='|'.join(sorted(proofs)))
def one(args):
    b=args[0];f=b[0];batch=args[1]
    if '--watch'in sys.argv:
        while not f.exists():time.sleep(1)
    extended=batch==2
    rec.paired=paired if extended else pilot.paired
    rec.cases=cases
    src=more.expand(b)if extended else rec.prior.expand(b[1])
    calls=[];inputs=[]
    with lzma.open(f)as lines:
        for (t,x),line in zip(src,lines,strict=True):
            data,plans,cert=rec.decode(t,x,json.loads(line))
            z,y=audit(t,x,data,plans,cert,batch)
            calls+=z;inputs.append(y)
    print('PASS',f.name,len(calls),sum(r['plans']for r in inputs),flush=True)
    return calls,inputs
def savecsv(p,rows):
    with lzma.open(p,'wt',preset=3)as f:
        w=csv.DictWriter(f,rows[0].keys(),lineterminator='\n');w.writeheader();w.writerows(rows)
def replay(batch):
    out.mkdir(parents=True,exist_ok=True)
    blocks=list((rec if batch==1 else more).batches())
    tasks=[(b,batch)for b in blocks]
    with mp.Pool(int(os.getenv('AUDIT_WORKERS','5')))as workers:
        chunks=list(workers.imap(one,tasks,chunksize=1))
    calls=[];inputs=[]
    for z,q in chunks:calls+=z;inputs+=q
    assert len(calls)=={1:40000,2:16150}[batch]
    assert len(set((x['tag'],x['arm'])for x in calls))==len(calls)
    assert len(inputs)==len(set(x['tag']for x in inputs))=={1:2300,2:2600}[batch]
    write(out/f'inputs{batch}.csv',inputs);savecsv(out/f'calls{batch}.csv.xz',calls)
    print('VERIFIED',batch,len(calls),sum(x['plans'] for x in inputs),max(x['max_J_error']for x in inputs),flush=True)
if __name__=='__main__':replay(int(sys.argv[1]))

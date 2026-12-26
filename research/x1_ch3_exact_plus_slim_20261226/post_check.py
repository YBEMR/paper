"""Check a second time against the audited path dictionaries. Preserve the fresh process clocks."""
import sys,os,gzip,csv,lzma,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as rec
import follow_records as more
from post import *
assert dispatch()==(root/'post.json').read_text()
path=saved/'post.jsonl.xz'
def pack(t,a):
    f=S/'obs'/(t+'-'+a+'.gz')
    if '--watch' in sys.argv:
        while not f.exists():time.sleep(2)
    z=json.loads(gzip.decompress(f.read_bytes()))
    assert z['tag']==t and z['arm']==a
    r=z['row'];h=z.get('receipt')
    if h is None:assert r['status']=='proof'
    else:
        assert h['tag']=='EF_'+t+'_'+a and h['certs']==len(z['cert'])
        assert (h['status']=='safe')==bool(r['winner'])
        assert h['J']==z['cert'].get(r['winner'],{}).get('J')
        for u,v in [('winner','winner'),('seeds','initial'),('picks','picks'),('tuned','after'),('local_hash','menu_hash'),('jobs_hash','jobs')]:
            assert h[u]==r[v]
    # The independently audited plan dictionary holds (f,s,e) columns.
    p={h:list(map(list,zip(*m)))for h,m in z['plans'].items()}
    assert set(p)==set(z['cert'])
    return [z['core'],r,rank(z['cert']),rank(p)]
def compress():
    dest=path.with_suffix('.part')
    with lzma.open(dest,'wt',preset=3)as f:
        for i,t in enumerate(queue):
            f.write(canon([t,{a:pack(t,a)for a in paired(t)}])+'\n')
            if i%100==99:print('packed',i+1,flush=True)
    dest.replace(path)
def check(t,a,base,plans,packed):
    core,r,cd,pd=packed;old=base['row'];cfg=C[a]
    mirror=a=='Mirror'
    skip={'winner','status','stage_s','wall','cpu'}
    project=lambda d:{k:v for k,v in d.items()if k not in skip}
    assert project(r)==project(old),(t,a,'inputs or paths differ')
    chosen=old['after'] if not mirror else old['initial']+old['after']
    if not mirror:assert old['initial']==old['picks']and len(chosen)==len(old['initial'])<=cfg.width
    cert={h:base['cert'][h]for h in chosen}
    assert rank(cert)==cd and rank({h:plans[h]for h in cert})==pd
    safe=[h for h in cert if cert[h]['safe']]
    w=min(safe,key=lambda h:(cert[h]['J'],h),default=None)
    status='ok' if w else 'temperature' if cert else 'proof' if 'proof'in r else 'timing' if r['checks']else 'empty'
    assert w==r['winner']and status==r['status']
    if mirror:assert w==old['winner'] and status==old['status']
    v=cert.get(w,{})
    init_j=(min((cert[h]['J']for h in r['initial'] if cert[h]['safe']),default='') if mirror else '')
    assert 0<r['cpu']<600 and 0<r['wall']<600
    stage=r.get('stage_s',{})
    return dict(tag=t,arm=a,batch=3,core=core,position=paired(t).index(a),status=status,cpu_s=r['cpu'],wall_s=r['wall'],
       J=v.get('J',''),peak_C=v.get('peak',''),upper_C=v.get('upper',''),winner=w or '',mapping=v.get('mapping',''),
       checks=r['checks'],seeds=len(r['initial']),tuned=len(r['picks']),certs=len(cert),init_J=init_j,
       unsafe=sum(not z['safe']for z in cert.values()),menu_n=sum(r.get('menu',[])),supplements=len(r.get('prefix',[])),
       menu_hash=r.get('menu_hash',''),**{field+'_ms':stage.get(field,0)*1000 for field in ('menu','candidate','nomination','refine','certificate')})
def blocks():
    for module,study in [(rec,pilot),(more,study2)]:
        rec.cases,rec.paired=study.cases,study.paired
        for b in module.batches():
            it=more.expand(b)if module==more else rec.prior.expand(b[1])
            with lzma.open(b[0])as lines:
                for (t,x),line in zip(it,lines,strict=True):
                    data,plans,_=rec.decode(t,x,json.loads(line))
                    yield t,data,plans
def verify():
    with lzma.open(path)as f:full=dict(json.loads(line)for line in f)
    assert list(full)==list(queue)
    rows={}
    for t,data,plans in blocks():
        for a in paired(t):
            if source[a] in data:
                assert (t,a)not in rows
                rows[t,a]=check(t,a,data[source[a]],plans,full[t][a])
        assert set(full[t])==set(paired(t))and len({v[0]for v in full[t].values()})==1
    z=[rows[t,a]for t in queue for a in paired(t)]
    assert len(z)==len(rows)==9700
    with lzma.open(out/'calls3.csv.xz','wt',preset=3)as f:
        w=csv.DictWriter(f,z[0].keys(),lineterminator='\n')
        w.writeheader();w.writerows(z)
    print('VERIFIED 3',len(z),sum(r['certs']for r in z),flush=True)
if __name__=='__main__':
    if '--pack' in sys.argv:compress()
    verify()

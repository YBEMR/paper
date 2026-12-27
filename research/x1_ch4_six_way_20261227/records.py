"""Read native solver logs, verify decision metadata and package the six winners for replay."""
import os,sys,json,csv,hashlib,gzip,lzma,math
from pathlib import Path
root=Path(__file__).resolve().parent
work=Path(os.environ.get('OUT',root/'work'))
hold=Path(os.environ.get('HOLD',root.parent/'x1_ch4_lean_holdout_20261227'))
logs=Path(os.environ.get('LOGDIR',root/'records'))
tables=Path(os.environ.get('TABLES',root/'tables'))
def digest(x):return hashlib.sha256(x).hexdigest()
def read(p):return json.loads(p.read_bytes())
assert digest((hold/'manifest.json').read_bytes())=='250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8'
m=read(hold/'manifest.json')
cases=m['cases'];tags=sorted(cases)
assert len(tags)==1850 and set(tags)=={x['tag']for x in m['layout']+m['thermal']}
ours=['F4','Freq2']
lit=['Zhou','Li','CAuWS','Yao-GE']
arms=ours+lit
base={(x['rate'],x['pair']):x['tag']for x in m['thermal']if x['ambient']==35}
seeds={r['tag']:base[r['rate'],r['pair']]for r in m['thermal']}
def seed(t):
    return int.from_bytes(hashlib.sha256(f'X1-Yao-251225:{seeds.get(t,t)}:0'.encode()).digest()[:4],'big')
def write(name,rows):
    tables.mkdir(exist_ok=True,parents=True)
    with (tables/(name+'.csv')).open('w',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def gz(p):
    with gzip.open(p,'rt')as f:return json.load(f)
def convert(t,a,x):
    """Compact evidence. Retain certificates for alternative plans and all final plan coordinates."""
    w=x['winner']
    if a in ours:
        plan=x.get('plan')
        detail={k:x[k]for k in ('checks','slots','pairs')}
        cert=x['cert']
    else:
        assert (x['tag'],x['arm'],x['trial'])==(t,'GE'if a=='Yao-GE'else a,0)
        assert set(x['plans'])==set(x['cert'])=={z['id']for z in x['attempts']if z.get('id')}
        plan=x['plans'].get(w)
        cert={h:[z['safe'],z['J'],z['peak'],z['upper'],z['mapping']]for h,z in x['cert'].items()}
        assert all(z['unc']==0 for z in x['cert'].values()if z['safe'])
        attempts=[{k:v for k,v in s.items()if k not in ('rejected','seen_modes','trace','greedy_cert')}for s in x['attempts']]
        if a=='Yao-GE' and attempts:
            q=x['attempts'][0];trace=q['trace']
            assert len(trace)==101 and q['seed']==seed(t)
            assert all(trace[i][-1]<=trace[i+1][-1] for i in range(100))
            assert bool(w)==bool(trace[-1][-1])
            if w:assert abs(1/cert[w][1]-trace[-1][-1])<1e-9
            attempts[0]['last']=trace[-1]
            attempts[0]['trace_hash']=digest(json.dumps(trace,separators=(',',':')).encode())
        detail=dict(attempts=attempts)
    return dict(status=x['status'],winner=w,cpu=x['cpu'],wall=x['wall'],core=x.get('core'),
        jobs=x.get('jobs'),inlet=x.get('inlet'),cert=cert,plan=list(map(list,zip(*plan)))if plan else None,**detail)
def raw(t):
    d=gz(work/'own'/(t+'.gz'))
    assert set(d)==set(ours)
    for a in lit:
        key='GE'if a=='Yao-GE'else a
        d[a]=gz(work/'lit'/(key+'_'+t+'.gz'))
    return {a:convert(t,a,d[a])for a in arms}
def check(t,d,old):
    assert list(d)==arms
    assert len({x["core"] for x in d.values()})==1
    b=d['F4'];s=d['Freq2']
    assert len({x['jobs']for x in d.values()if x['jobs']})==1
    temps=[z['inlet']for z in d.values()if z['inlet']is not None]
    assert max(temps)-min(temps)<1.e-6 and max(temps)<=80,(t,temps)
    assert [p for p,h in s['pairs']]==[p for p,h in b['pairs'][:len(s['pairs'])]]
    for a,z in d.items():
        cert=z['cert'];w=z['winner'];status=z['status']
        assert (status=='ok')==bool(w)==bool(z['plan'])
        assert z['cpu']>0 and z['wall']>0
        assert w==min((h for h,q in cert.items()if q[0]),key=lambda h:(cert[h][1],h),default=None)
        assert all(q[1]>0 and max(q[2:4])<=80 for q in cert.values()if q[0])
        if a in ours:
            o=old[t]
            # Compare with the previous host separately; BLAS kernels may differ.
            pairs=z['pairs'];assert len(pairs)<=4 and z['checks']<=384
            assert all(cert[h][4]==b['cert'][p][4] for p,h in pairs)
            safe={h for p,h in pairs if cert[h][0]}
            assert set(cert)=={h for p,h in pairs}|({p for p,h in pairs} if a=='F4'or not safe else set())
            if a=='Freq2':
                for i in range(2,len(pairs)):assert not any(h in safe for p,h in pairs[:i])
                assert len(pairs)==len(b['pairs'])or (len(pairs)>=2 and safe)
        else:
            p=z['attempts']
            if status=='proof':assert not p
            elif a=='CAuWS':assert [r['setting']for r in p]==[[4,0.],[8,0.],[4,4.],[8,4.]]
            elif a=='Yao-GE':assert len(p)==1 and p[0]['seed']==seed(t)
            else:assert len(p)==24 or p[-1].get('why')=='budget'
def oldrows():
    f=hold/'tables'/'paired.csv'
    if not f.exists():f=hold/'paired.csv'
    assert digest(f.read_bytes())=='2fdd3b8a3781d8f93f5c3e8afaeb3d933cf1832701169dd42771acb109571614'
    with f.open()as h:return {r['tag']:r for r in csv.DictReader(h)}
def readall():
    old=oldrows()
    seen=set()
    for z in sorted(logs.glob('*.jsonl.xz')):
        with lzma.open(z,'rt')as f:
            for line in f:
                t,d=json.loads(line)
                assert t not in seen;seen.add(t)
                check(t,d,old)
                yield t,d
    assert sorted(seen)==tags
def package():
    old=oldrows();logs.mkdir(exist_ok=True,parents=True)
    assert len(list((work/'lit').glob('*.gz')))==7400
    assert len(list((work/'own').glob('*.gz')))==1850
    drift=[]
    for i in range(0,len(tags),50):
        p=logs/('batch%02d.jsonl.xz'%(i//50))
        with lzma.open(p,'wt',preset=4)as f:
            for t in tags[i:i+50]:
                d=raw(t);check(t,d,old)
                for a in ours:
                    o=old[t];z=d[a];w=z['winner']
                    e=z['cert'][w][1] if w else None
                    de=e-float(o[a+'_J']) if w and o[a+'_J'] else None
                    drift.append(dict(tag=t,arm=a,same_status=int(o[a+'_status']==z['status']),
                        same_plan=int((o[a+'_winner']or None)==w),same_maps=int(len(z['pairs'])==int(o[a+'_maps'])),delta_J=de))
                f.write(json.dumps([t,d],allow_nan=False,separators=(',',':'))+'\n')
        print(p.name,p.stat().st_size,flush=True)
    write('host_check',drift)
if __name__=='__main__':package()

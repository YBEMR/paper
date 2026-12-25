"""Post-hoc direct reruns at every Two or ColdDP coverage difference on the fine grid."""
from pathlib import Path
from itertools import zip_longest
import sys,gzip,json,lzma
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import summary as s

def jobs():
    diffs=s.read(s.T/'grid_changes.csv.xz')
    result=[]
    for v in diffs:
        if v['arm'] not in ['Two','ColdDP'] or bool(v['Both'])==bool(v['winner']):continue
        arms=['Both',v['arm']]
        if v['arm']=='Two':arms.append('DP2')
        result.append((2,'boundary',v['tag'],float(v['cap_C']),arms))
    assert len({(t,l)for _,_,t,l,_ in result})==len(result)
    return sorted(result)

def files():
    return [s.D/f'{g}-{t}-{l}.gz' for k,g,t,l,_ in jobs()]

def archive(mode):
    path=P/'raw/boundary.jsonl.xz'
    names=files()
    if mode=='pack':
        assert not path.exists()
        with lzma.open(path,'wb') as out:
            for n in names:out.write(gzip.decompress(n.read_bytes())+b'\n')
    with lzma.open(path,'rb') as stream:
        for n,line in zip(names,stream,strict=True):
            data=line.removesuffix(b'\n')
            q=json.loads(data)
            assert n.name==f"boundary-{q['tag']}-{q['limit']}.gz"
            if mode=='unpack' and not n.exists():n.write_bytes(gzip.compress(data,mtime=0))
            assert gzip.decompress(n.read_bytes())==data

def report():
    import audit
    cache={};rows=[]
    diffs={(v['tag'],float(v['cap_C']),v['arm']):v for v in s.read(s.T/'grid_changes.csv.xz')}
    for job,file in zip(jobs(),files(),strict=True):
        _,g,t,l,arms=job
        audit.check(file,cache)
        q=json.load(gzip.open(file));z=q['cert']
        assert list(q['arms'])==arms
        for a,r in q['arms'].items():
            diff=diffs[t,l,arms[1] if a=='Both' else a]
            h=r['winner']
            assert (h or '')==diff['Both' if a=='Both' else 'winner']
            assert len(r['after'])==min(len(r['initial']),2 if a=='DP2' else 4)
            for i,(k,v) in enumerate(zip_longest(r['initial'],r['after']),1):
                after=z.get(v,{})
                rows.append(dict(tag=t,limit_C=l,arm=a,status=r['status'],rank=i,
                            initial=k,initial_sample_C=z[k]['peak'],after=v,after_sample_C=after.get('peak'),
                            certified_upper_C=after['upper'] if after.get('safe') else None,after_J=after.get('J'),
                            chosen=int(h is not None and h in (k,v)),winner=h))
    s.write('boundary_audit.csv', [cache[k]for k in sorted(cache)])
    s.write('boundary.csv',rows)
    print('reruns',len(jobs()),sum(len(v[-1]) for v in jobs()),'checked',len(cache))

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='solve':
        import run
        run.jobs=jobs()
        run.main(2,1,'run')
    elif mode=='report':report()
    elif mode in ['pack','unpack','check']:archive(mode)
    else:raise ValueError(mode)

"""Confirm independently timed endpoints exactly match the first k paths already audited."""
import sys,os,lzma,gzip,json,statistics as st,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import ROOT,S,cases,raw,tab,read,write,digest,key,group,family
from pack import batches
T=Path(os.getenv('BEAM_EXTRA',ROOT/'timings'))
methods=['Sequential','Unified','End1','End2','End4']
def parts():
    unique={}
    for t,c in cases.items():unique.setdefault(key(c),t)
    tags=list(unique.values())
    for i in range(0,len(tags),100):
        yield T/f'r{i//100}.jsonl.xz',tags[i:i+100]
def pack():
    T.mkdir(parents=True,exist_ok=True)
    for file,tags in parts():
        with lzma.open(file,'wb',preset=3)as out:
            for t in tags:
                out.write(gzip.decompress((S/'tail'/(t+'.gz')).read_bytes())+b'\n')
def certify(t,r,base):
    assert r['tag']==base['tag']==t
    assert list(r['data'])==sorted(methods,key=lambda a:digest(['terminal',t,a]))
    out={}
    for a in methods:
        add=a.startswith('End')
        n=int(a[-1])if add else 4
        old=base['rows']['State16' if add else a]
        d=r['data'][a];z=d['row'];o=d['cert']
        assert z['jobs']==old['jobs'] and z['menu']==old['menu'] and z.get('menu_hash')==old.get('menu_hash')
        assert z['initial']==old['initial'][:n] and z['after']==old['after'][:n]
        assert set(o)==set(z['initial']+z['after'])
        for h in o:assert o[h]==base['cert'][h]
        w=min((h for h in o if o[h]['safe']),key=lambda h:(o[h]['J'],h),default=None)
        assert w==z['winner'] and (z['status']=='ok')==(w is not None)
        if not add or n==4:assert w==old['winner'] and z['status']==old['status']
        assert 0<z['cpu']<600 and 0<z['wall']<600
        out[a]=dict(tag=t,method=a,group=group(t),family=family(t),status=z['status'],J=o[w]['J'] if w else '',
                    cpu_ms=z['cpu']*1000,wall_ms=z['wall']*1000,paths=len(z['initial']),full_tests=z['checks'],winner=w or '')
    return out
def main():
    if '--pack'in sys.argv:pack()
    records={}
    for f,ts in parts():
        with lzma.open(f,'rt')as lines:
            for t,line in zip(ts,lines,strict=True):records[t]=json.loads(line)
    assert len(records)==946
    data={}
    for file,tags in batches():
        with lzma.open(file,'rt')as src:
            for t,line in zip(tags,src,strict=True):
                if t in records:data[t]=certify(t,records[t],json.loads(line))
    good={x['tag']for x in read(tab/'common_savings.csv')}
    assert set(data)==set(records)
    write(tab/'endpoints.csv',[data[t][a]for t in sorted(data) for a in methods])
    def mean(x):
        x=list(x)
        return st.fmean(x)if x else ''
    summary=[]
    for label in ('unique','standard','order','stress','hot','fresh'):
        ids=[t for t in sorted(data)if label=='unique'or family(t)==label]
        joint=[t for t in ids if t in good]
        for a in methods:
            r=[data[t][a]for t in ids]
            cpu=sorted(x['cpu_ms']for x in r)
            both=[t for t in ids if data[t][a]['J'] and data[t]['End4']['J']]
            summary.append(dict(scope=label,method=a,n=len(ids),solved=sum(x['status']=='ok' for x in r),cpu_ms=mean(cpu),
              median_ms=st.median(cpu),p95_ms=cpu[math.ceil(.95*len(cpu))-1],common13=len(joint),
              common_J=mean(data[t][a]['J']for t in joint),vs_seq_pct=mean(100*(1-data[t][a]['J']/data[t]['Sequential']['J'])for t in joint),
              both_end4=len(both),extra_energy_vs_end4_pct=mean(100*(data[t][a]['J']/data[t]['End4']['J']-1)for t in both),
              changed_vs_end4=sum(data[t][a]['winner']!=data[t]['End4']['winner']for t in both)))
    write(tab/'end_summary.csv',summary)
    print('PASS',len(data)*len(methods),flush=True)
if __name__=='__main__':main()

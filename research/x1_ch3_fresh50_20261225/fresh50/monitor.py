from pathlib import Path
import collections,sys,json,gzip,time
D=Path(__file__).resolve().parent/'results'
def load(f):return json.loads(gzip.decompress(f.read_bytes()))
def late(v):
    for r in v.get('attempts',[]):
        if 'limit' in str(r.get('why')) or 'budget' in str(r.get('why')) or 'timeout' in str(r.get('why')) or r.get('stats',{}).get('nonoptimal_incumbents',0):return True
    return False
def desc(a,k):
    files=list((D/a).glob('F%d*.gz'%k))
    if not files:return
    data=[load(t)for t in files]
    nc=len(files);dt=sum(v['wall']for v in data)
    z=collections.Counter(str(r['why']).split(':')[0] for v in data for r in v.get('attempts',[]))
    print(a,k,nc,sum(bool(v['winner'])for v in data),round(dt/nc,2),round(max(v['wall']for v in data),2),sum(late(v)for v in data),dict(z) if a in ('cauws','CAcheck') else '')
if __name__=='__main__':
    print('arm K n ok meanWall maxWall affected')
    for a in (sys.argv[1:] or ['cauws','CAcheck','niknafs','Zhou','Li','Both','Global','Exact']):
        for k in [2,4]:desc(a,k)

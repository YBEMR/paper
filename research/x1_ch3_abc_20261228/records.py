"""Only immutable, four-arm, atomic per-tag results are admitted to the archive."""
from pathlib import Path
import csv,os,hashlib,json,lzma,gzip,math
ROOT=Path(__file__).resolve().parent
WORK=Path(os.environ.get('OUT',ROOT/'work'))
HOLD=Path(os.environ.get('HOLD',ROOT.parent/'x1_ch4_lean_holdout_20261227'))
TABLES=Path(os.environ.get('TABLES',ROOT/'tables'))
RECORDS=Path(os.environ.get('RECORDS',ROOT/'records'))
ARMS=('MP','A','B','C')
def sha(b):return hashlib.sha256(b).hexdigest()
source=(HOLD/'manifest.json').read_bytes()
assert sha(source)=='250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8'
M=json.loads(source); CASES=M['cases']; TAGS=sorted(CASES)
assert len(TAGS)==1850 and set(TAGS)==set(x['tag'] for x in M['layout']+M['thermal'])
def oldrows():
    p=HOLD/'tables'/'paired.csv'
    if not p.is_file():p=HOLD/'paired.csv'
    assert sha(p.read_bytes())=='2fdd3b8a3781d8f93f5c3e8afaeb3d933cf1832701169dd42771acb109571614'
    with p.open() as h:rows={x['tag']:x for x in csv.DictReader(h)}
    assert sorted(rows)==TAGS
    return rows
def write(name,rows,fields=None):
    TABLES.mkdir(exist_ok=True,parents=True)
    with (TABLES/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def check(d):
    t=d['tag'];r=d['rows']
    assert t in CASES and list(r)==d['order'] and set(r)==set(ARMS)
    assert len({v.get('jobs') for v in r.values()})==len({v.get('inlet') for v in r.values()})==1
    assert set(d['plans'])=={z['winner']for z in r.values() if z['winner']}
    for a,z in r.items():
        w=z['winner'];cert=z['cert'];pairs=z['pairs']
        assert z['cpu']>=z['dp']>=0 and min(z['cpu'],z['wall'])>0
        assert 0<=len(pairs)<=min(z['checks'],4) and z['checks']<=384
        assert set(cert)=={h for pair in pairs for h in pair}
        assert len(set(cert[p][4] for p,h in pairs))==len(pairs)
        assert all(cert[p][4]==cert[h][4] for p,h in pairs)
        assert bool(pairs)==bool(z['dp'])
        assert w==min((h for h,c in cert.items() if c[0]),key=lambda h:(cert[h][1],h),default=None)
        assert all(math.isfinite(c[1]) and c[1]>0 and (not c[0] or max(c[2:4])<=80)for c in cert.values())
        assert z['status']==('ok' if w else 'temperature' if pairs else 'proof' if z.get('proof') else 'timing' if z['checks'] else 'empty')
def readraw(t):
    with gzip.open(WORK/'obs'/(t+'.gz'),'rt')as f:d=json.load(f)
    assert d['tag']==t
    check(d)
    return d
def readall():
    seen=[]
    for p in sorted(RECORDS.glob('batch*.jsonl.xz')):
        with lzma.open(p,'rt')as f:
            for l in f:
                d=json.loads(l);check(d)
                seen.append(d['tag']);yield d
    assert seen==TAGS
def pack():
    assert sorted(p.stem for p in (WORK/'obs').glob('*.gz'))==TAGS
    RECORDS.mkdir(exist_ok=True,parents=True)
    for start in range(0,len(TAGS),50):
        dst=RECORDS/('batch%02d.jsonl.xz'%(start//50))
        tmp=dst.with_suffix('.tmp')
        with lzma.open(tmp,'wt',preset=4)as f:
            for t in TAGS[start:start+50]:
                f.write(json.dumps(readraw(t),separators=(',',':'),allow_nan=False)+'\n')
        tmp.replace(dst)
    print('packed',len(TAGS),'tags',len(TAGS)*4,'calls')
if __name__=='__main__':pack()

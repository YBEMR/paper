"""Utilities for raw records, integrity checks and portable CSV files."""
import csv, gzip, hashlib, json, lzma, os
from pathlib import Path
R=Path(__file__).resolve().parent
T=R/'tables'
OUT=Path(os.environ.get('OUT',R/'tmp'))
PREV=Path(os.environ.get('PREV',R.parent/'x1_ch3_paired_20261224'))
C=json.loads((R/'cases.json').read_bytes())
TIMED=set(json.loads((R/'timed.json').read_bytes()))
ARMS=('Base','A','B','C','D')
EPS=1e-7

def check_files():
    for manifest,d in [('DESIGN.sha256',R),('PREVIOUS.sha256',PREV)]:
        for line in (R/manifest).read_text().splitlines():
            h,p=line.split()
            assert hashlib.sha256((d/p).read_bytes()).hexdigest()==h,p

def current(t,mode='batch'):
    with gzip.open(OUT/mode/(t+'.gz'),'rb') as f:
        return json.load(f)

def rows(mode='batch',partial=False):
    tags=set(C) if mode=='batch' else TIMED
    seen=set()
    if (OUT/mode).is_dir():
        for t in sorted(tags):
            if partial and not (OUT/mode/(t+'.gz')).exists():continue
            group=current(t,mode)
            assert group['tag']==t
            seen.add(t)
            yield group
    else:
        for f in sorted((R/'raw').glob(mode+'*.jsonl.xz')):
            for ln in lzma.open(f):
                group=json.loads(ln)
                assert group['tag'] in tags-seen
                seen.add(group['tag'])
                yield group
    if not partial:assert seen==tags

def save(name,rows):
    T.mkdir(exist_ok=True)
    data=list(rows)
    with (T/(name+'.csv')).open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in data for k in r)),lineterminator='\n')
        w.writeheader()
        w.writerows(data)

def read(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def energy(r):
    w=r['winner']
    return r['certs'][w]['J'] if w else None

def check_same(a,b):
    for k in ['winner','status','jobs_hash']:assert a[k]==b[k],k
    for k in ['local_hash','screened','screen_attempts','layer_sizes','events','seed_best','seeds_for_joint','joint_results','cut']:
        assert a['search'].get(k)==b['search'].get(k),k
    assert sorted(a['certs'])==sorted(b['certs'])
    for k,v in a['certs'].items():
        z=b['certs'][k]
        assert v['safe']==z['safe'] and v['mapping']==z['mapping']
        assert abs(v['J']-z['J'])<EPS and abs(v['upper']-z['upper'])<1e-6
    return abs((energy(a) or 0.)-(energy(b) or 0.))

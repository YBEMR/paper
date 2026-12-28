"""Archive primary schedules and timings. Replicates may only differ in timing/order."""
import os,sys,lzma,json,csv,gzip,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import ROOT, ARMS, order, manifest, GROUPS
TABLES=Path(os.getenv("TABLES", ROOT/"tables"))
ARCH=Path(os.getenv("ARCHIVE", ROOT/"observations"))
TIMES=("cpu","wall","cand","dp","ct")
def read(path=ARCH):
    for z in sorted(path.glob("batch*.jsonl.xz")):
        with lzma.open(z,"rt") as stream:
            for line in stream:
                yield json.loads(line)
def write(name,rows,fields=None):
    rows=list(rows)
    TABLES.mkdir(parents=True,exist_ok=True)
    with (TABLES/(name+".csv")).open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields or list(dict.fromkeys(k for s in rows for k in s)),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
def load(root,t):
    with gzip.open(root/(t+".gz")) as f:return json.load(f)
def slim(a):
    row={k:v for k,v in a.items() if k not in TIMES}
    if "rank" in row:
        row["rank"]={k:v for k,v in row["rank"].items() if k!="score_s"}
    return row
def times(a):
    return dict(**{k:a.get(k,0) for k in TIMES},score_s=a.get("rank",{}).get("score_s",0))
def encode(stream,tag,d):
    stream.write(json.dumps([tag,d],allow_nan=False,separators=(",",":"))+"\n")

def compact(d):
    return {k:slim(d['arms'][k]) for k in ARMS}

def fingerprint(d):
    return hashlib.sha256(json.dumps(compact(d),sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()

def pack(w):
    tags=sorted(manifest()['cases'])
    for j in (0,1):
        assert sorted(z.stem for z in (w/f"pass{j}").glob("*.gz"))==tags
    ARCH.mkdir(parents=True,exist_ok=True)
    assert not list(ARCH.glob("batch*"))
    for i in range(0,len(tags),100):
        with lzma.open(ARCH/f"batch{i//100:02d}.jsonl.xz","xt",preset=3) as f:
            for t in tags[i:i+100]:
                d,r=(load(w/f"pass{x}",t) for x in (0,1))
                assert d['input']==r['input'] and d['core']==r['core']
                assert list(d['arms'])==order(t,0) and list(r['arms'])==order(t,1)
                assert compact(d)==compact(r) and d['plans']==r['plans'],t
                assert set(d['plans'])=={y['winner'] for y in d['arms'].values()}-{None}
                d['plans']={h:list(zip(*v)) for h,v in d['plans'].items()}
                d['repeat_signature']=fingerprint(r)
                d['repeat']={k:times(y) for k,y in r["arms"].items()}
                encode(f,t,d)
    print("PASS",len(tags),"inputs x 2 methods x 2 orders, no decision or schedule drift",flush=True)
if __name__=="__main__":pack(Path(sys.argv[1]))

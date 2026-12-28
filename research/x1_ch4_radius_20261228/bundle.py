"""Archive primary schedules and timings. Replicates may only differ in timing/order."""
import os,sys,lzma,json,csv,gzip,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import ROOT,PRIOR,FIXED as BASE,ARMS,order,sample
TABLES=Path(os.getenv("TABLES", ROOT/"tables"))
ARCH=Path(os.getenv("ARCHIVE", ROOT/"observations"))
GROUPS=("original","holdout","hot")
TIMES=("cpu","wall","cand","dp","ct")
def manifest():
    raw=lzma.open(BASE/"manifest.json.xz","rb").read()
    assert hashlib.sha256(raw).hexdigest()=="143d319f39957461ae48496150bc61d81a0e3dcdb80682cda6bcb4dd5bfe2777"
    return json.loads(raw)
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
def primary(w):
    tags=sorted(manifest()["cases"])
    assert sorted(z.stem for z in (w/"primary").glob("*.gz"))==tags
    ARCH.mkdir(parents=True,exist_ok=True)
    assert not list(ARCH.glob("batch*"))
    for i in range(0,len(tags),100):
        with lzma.open(ARCH/f"batch{i//100:02d}.jsonl.xz","xt",preset=3) as f:
            for t in tags[i:i+100]:
                d=load(w/"primary",t)
                assert list(d["arms"])==order(t,0)
                assert set(d["plans"])=={r["winner"] for r in d["arms"].values()}-{None}
                d["plans"]={h:list(zip(*p)) for h,p in d["plans"].items()}
                encode(f,t,d)
    print("PASS",len(tags),"primary records",flush=True)
def repeats(w):
    m=manifest()
    tags=sorted(t for t in m["cases"] if sample(m["meta"][t]))
    assert len(tags)==445
    for j in (1,2):
        assert sorted(z.stem for z in (w/f"rep{j}").glob("*.gz"))==tags
    with lzma.open(ARCH/"repeats.jsonl.xz","xt",preset=3) as f:
        for t in tags:
            d=load(w/"primary",t)
            reps=[]
            for j in (1,2):
                r=load(w/f"rep{j}",t)
                assert r["core"]==d["core"] and r["input"]==d["input"]
                assert list(r["arms"])==order(t,j)
                assert all(slim(r["arms"][a])==slim(d["arms"][a]) for a in ARMS),t
                reps.append({a:times(v) for a,v in r["arms"].items()})
            encode(f,t,reps)
    print("PASS",len(tags),"repeated twice, decision records identical",flush=True)
if __name__=="__main__":
    {"primary":primary,"repeats":repeats}[sys.argv[1]](Path(sys.argv[2]))

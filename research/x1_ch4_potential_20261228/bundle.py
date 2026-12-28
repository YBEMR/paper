"""Lossless packing of all decision records, with repeated timings and the independent diagnostic."""
import os, sys, json, gzip, hashlib, lzma, csv, random
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE=Path(os.environ.get("C_DIR",ROOT.parent/"x1_ch4_fixed2_20261228"))
TABLES=Path(os.environ.get("TABLES",ROOT/"tables"))
ARCH=Path(os.environ.get("ARCHIVE",ROOT/"observations"))
ARMS=("F4","Freq2","C","P")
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
        writer=csv.DictWriter(f,fieldnames=fields or list(dict.fromkeys(k for s in rows for k in s)),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

def load(root,t):
    with gzip.open(root/(t+".gz")) as f:
        return json.load(f)

def slim(a):
    row={k:v for k,v in a.items() if k not in TIMES}
    if "rank" in row:
        row["rank"]={k:v for k,v in row["rank"].items() if k!="score_s"}
    return row

def times(a):
    return dict(**{k:a.get(k,0) for k in TIMES},score_s=a.get("rank",{}).get("score_s",0))

def pack(w):
    m=manifest()
    tags=sorted(m["cases"])
    sample={t for t in tags if (m["meta"][t]["pair"]-1)%10==0}
    assert len(sample)==445 and len(tags)==4450
    for folder in ["all4","primary","rep1","rep2","rep3"]:
        assert {z.stem for z in (w/folder).glob("*.gz")}==(sample if folder.startswith("rep") else set(tags))
    ARCH.mkdir(parents=True,exist_ok=True)
    assert not list(ARCH.glob("batch*"))
    for i in range(0,len(tags),100):
        with lzma.open(ARCH/f"batch{i//100:02d}.jsonl.xz","wt",preset=3) as f:
            for t in tags[i:i+100]:
                d=load(w/"primary",t)
                diag=load(w/"all4",t)
                assert diag["input"]==d["input"] and diag["core"]==d["core"]
                d["all4"]=diag["arms"]["All4"]
                assert sorted(d["arms"])==sorted(ARMS)
                assert set(d["plans"])=={r["winner"] for r in d["arms"].values()}-{None}
                d["plans"]={h:list(zip(*p)) for h,p in d["plans"].items()}
                if t in sample:
                    d["repeat"]=[]
                    for j in range(1,4):
                        q=load(w/f"rep{j}",t)
                        assert q["input"]==d["input"] and q["core"]==d["core"]
                        assert all(slim(q["arms"][a])==slim(d["arms"][a]) for a in ARMS),t
                        d["repeat"].append({a:times(b) for a,b in q["arms"].items()})
                f.write(json.dumps([t,d],allow_nan=False,separators=(",",":"))+"\n")
        print("packed",min(i+100,len(tags)),flush=True)
    print("PASS",len(tags),"four-way records and diagnostics plus",len(sample)*3,"rotations")

if __name__=="__main__":
    pack(Path(sys.argv[1]))

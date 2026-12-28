"""Store and read inputs, all attempts, certificates and returned plans in stable order."""
from pathlib import Path
import gzip, json, lzma, sys, os, hashlib

ROOT=Path(__file__).resolve().parent
ARMS=("F4","Freq2","C")
GROUPS=("original","holdout","hot")
TABLES=Path(os.environ.get("TABLES", ROOT/"tables"))
ARCHIVE=Path(os.environ.get("ARCHIVE",ROOT/"observations"))


def rows(directory=None):
    directory = directory or ARCHIVE
    for path in sorted(directory.glob("batch*.jsonl.xz")):
        with lzma.open(path,"rt") as fp:
            for line in fp:
                tag,d=json.loads(line)
                yield tag,d


def write(name,data):
    import csv
    path=TABLES/(name+".csv")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="") as f:
        if not data:
            f.write("tag\n")
            return
        fields=list(dict.fromkeys(k for r in data for k in r))
        w=csv.DictWriter(f,fields,lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def load(tag, folder):
    d=json.loads(gzip.decompress((folder/(tag+".gz")).read_bytes()))
    assert set(d["arms"])==set(ARMS)
    return d


def subset(d):
    # F-QLDP can take extra steps only when tuned plans 1 & 2 are unsafe.
    r=d["arms"]["Freq2"]
    p=r["pairs"]
    return bool(p) and not any(r["cert"][q][0] for _,q in p[:2])


def choose(m,folder):
    # Predefined 1 in 10 blocks plus every input exercising either branch.
    return sorted(t for t,x in m["meta"].items()
                  if (x["pair"]-1)%10==0 or subset(load(t,folder)))


def pack(m,main,extra):
    assert set(p.stem for p in main.glob("*.gz"))==set(m["cases"])
    chosen=set(choose(m,main))
    for folder in extra:
        assert {p.stem for p in folder.glob("*.gz")}==chosen
    assert len(extra)==2
    ARCHIVE.mkdir(parents=True,exist_ok=True)
    assert not list(ARCHIVE.glob("batch*"))
    tags=sorted(m["cases"])
    for i in range(0,len(tags),100):
        path=ARCHIVE/("batch%02d.jsonl.xz"%(i//100))
        with lzma.open(path,"wt",preset=3) as fp:
            for t in tags[i:i+100]:
                d=load(t,main)
                # Store each distinct winning plan once per case, as f[], start[], end[].
                winners={x["winner"] for x in d["arms"].values()}-{None}
                assert set(d["plans"])==winners
                d["plans"]={h:list(zip(*plan)) for h,plan in d["plans"].items()}
                if t in chosen:
                    d["repeat"]=[]
                    for folder in extra:
                        r=load(t,folder)
                        assert r["input"]==d["input"] and r["core"]==d["core"] and set(r["arms"])==set(ARMS)
                        for a,x in r["arms"].items():
                            keys=set(x)-{"cpu","wall","dp","ct"}
                            assert all(x[k]==d["arms"][a][k] for k in keys),(t,a,folder)
                        d["repeat"].append(dict(core=r["core"],arms={
                            a:{k:x[k] for k in ("cpu","wall","dp","ct")} for a,x in r["arms"].items()}))
                fp.write(json.dumps([t,d],allow_nan=False,separators=(",",":"))+"\n")
    print("packed",len(tags),"paired cases and",len(chosen)*2,"rotated repetitions")


if __name__=="__main__":
    sys.path.insert(0,str(ROOT))
    import design
    m=design.checked()
    if sys.argv[1]=="subset":
        tags=choose(m,Path(sys.argv[2]))
        Path(sys.argv[3]).write_text("".join(t+"\n" for t in tags))
        print("repeat",len(tags))
    elif sys.argv[1]=="pack":
        pack(m,Path(sys.argv[2]),list(map(Path,sys.argv[3:])))
    else:
        raise ValueError("expected subset or pack")


def manifest():
    with lzma.open(ROOT/"manifest.json.xz","rb") as fp:
        raw=fp.read()
    assert hashlib.sha256(raw).hexdigest()==(ROOT/"design.sha256").read_text().split()[0]
    return json.loads(raw)

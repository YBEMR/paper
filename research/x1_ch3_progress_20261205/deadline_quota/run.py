"""Compare identical frozen task streams, changing only the quota domain."""
import argparse
import gzip
import json
import sys
from functools import partial
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"four_task_tight"))
import four
from four import formal, x
CFG=json.loads((HERE/"design.json").read_text())
OUT=HERE/"results"

def load_record(path):
    return json.loads(gzip.decompress(path.read_bytes()))

def parent_record(dim,cid):
    if dim=="four":
        directory=four.HERE/"results"
    elif cid.startswith("H"):
        directory=four.HERE/"results"
        cid="control_"+cid
    else:
        directory=formal.OUT
    return load_record(directory/(cid+".json.gz"))

def four_case(cid):
    if cid in CFG["adjacent_ms"]:
        return dict(parent_record("four","tight")["case"],id=cid,deadline_ms=CFG["adjacent_ms"][cid])
    return parent_record("four",cid)["case"]

def write_record(path,r):
    raw=json.dumps(r,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode()
    path.write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))

def record_failure(path):
    from failure_certificate import explain
    r=load_record(path)
    if r["history"]["safe"] and not r["methods"]["Proposed"]["winner"]:
        r["deadline_diagnosis"]=explain(x.np.asarray(r["jobs"]),x.px.dur)
        write_record(path,r)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("tasks",choices=("two","four"))
    ap.add_argument("--profile",choices=tuple(CFG["four"]),default="central")
    ap.add_argument("--mode",choices=("bounded","original"),default="bounded")
    source=ap.add_mutually_exclusive_group()
    source.add_argument("--ids",nargs="+")
    source.add_argument("--config",type=Path,help="A single case in the archived case JSON format")
    ap.add_argument("--output",type=Path,help="Output directory for compressed results")
    args=ap.parse_args()
    if args.tasks=="two" and args.profile!="central":ap.error("two-task cases use E0")
    registered=(CFG["four"][args.profile] if args.tasks=="four" else sum(CFG["two"].values(),[]))
    if args.tasks=="four" and args.profile=="central":registered=registered+list(CFG["adjacent_ms"])
    if args.config:
        case=json.loads(args.config.read_text(encoding="utf8"))
        cid=case["id"]
        if not cid or not all(ch.isalnum() or ch in "_-" for ch in cid):
            ap.error("case id must be a simple name")
        if args.output is None:ap.error("custom cases require an output directory")
        if args.tasks=="four" and (case["plant"]!=four.CFG["plant"] or case["profile"]!=args.profile):
            ap.error("select the matching four-task profile and reference plant")
        cases=[case]
    else:
        ids=args.ids or registered
        if not set(ids)<=set(registered):ap.error("unknown case ID for this task/profile")
        cases=[four_case(cid) if args.tasks=="four" else parent_record("two",cid)["case"] for cid in ids]
    out=args.output if args.output is not None else OUT/args.tasks/args.mode
    out.mkdir(parents=True,exist_ok=True)
    bounded=args.mode=="bounded"
    if args.tasks=="four":
        four.run_cases(args.profile,cases,deadline_bounds=bounded,output=out,methods=CFG["arms"])
        if bounded:
            for c in cases:record_failure(out/(c["id"]+".json.gz"))
        return
    for c in cases:
        cid=c["id"]
        r=formal.solve_case(c,CFG["arms"],partial(formal.menu,deadline_bounds=bounded))
        winners={a["winner"] for a in r["methods"].values()}
        r["plans"]={k:v for k,v in r["plans"].items() if k in winners}
        write_record(out/(cid+".json.gz"),r)
        if bounded:record_failure(out/(cid+".json.gz"))
        print(cid,r["methods"]["Proposed"]["winner"],flush=True)

if __name__=="__main__":main()

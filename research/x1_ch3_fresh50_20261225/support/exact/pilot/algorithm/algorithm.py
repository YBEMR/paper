"""Core candidate CLI and isolated Python interface. No historical drivers required."""
from pathlib import Path
import gzip, json, os, subprocess, sys, sysconfig, argparse
HERE=Path(__file__).resolve().parent


def load(path):
    b=path.read_bytes()
    return json.loads(gzip.decompress(b) if path.suffix==".gz" else b)


def registered_cases():
    return load(HERE/"cases.json")


def _worker():
    if not (sys.flags.isolated and sys.flags.no_site and __debug__):
        raise RuntimeError("Worker must run isolated with assertions enabled")
    def offline(event,args):
        if event in ("socket.connect","socket.bind","socket.getaddrinfo","socket.sendto"):
            raise RuntimeError("Offline worker")
    sys.addaudithook(offline)
    for lib in ("OPENBLAS","MKL","OMP","NUMEXPR","NUMBA","BLIS"):
        os.environ[lib+"_NUM_THREADS"]="1"
    os.environ["VECLIB_MAXIMUM_THREADS"]="1"
    for key in ("platlib","purelib"):
        path=sysconfig.get_path(key)
        if path not in sys.path:
            sys.path.append(path)
    sys.path.insert(0,str(HERE/"engine"))
    import entry
    return entry


def _invoke(action,data):
    cmd=[sys.executable,"-I","-S","-B","-X","utf8",str(HERE/"algorithm.py"),action]
    result=subprocess.run(cmd,input=json.dumps(data,allow_nan=False),capture_output=True,encoding="utf8")
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def solve(case):
    """Return a JSON-safe delivery or a classified failure, including capacity proofs."""
    return _invoke("--worker",case)


def records(cases):
    """Return the frozen record schema for a homogeneous batch, one process per batch."""
    records=_invoke("--batch",list(cases))
    try:
        import numpy as np
    except ImportError:
        yield from records
        return
    for record in records:
        for key in ("entry","jobs","initial_rise_K"):
            record[key]=np.asarray(record[key])
        for key,plan in record["plans"].items():
            record["plans"][key]=np.asarray(plan,dtype=np.int64)
        if "entry" in record["history"]:
            record["history"]["entry"]=np.asarray(record["history"]["entry"])
        yield record


def delivery(record):
    winner=record["methods"].get("Proposed",{}).get("winner")
    diagnosis=record.get("deadline_diagnosis",{})
    status=("invalid_history" if not record["history"]["safe"] else "safe" if winner else
            "proven_infeasible" if diagnosis.get("status")=="proven_infeasible" else "no_safe_schedule_found")
    result={k:record[k] for k in ("case","entry","initial_rise_K","history","jobs","jobs_hash","H_ticks")}
    result.update(status=status,winner=winner,diagnosis=diagnosis,search=record["methods"].get("Proposed"),
                  certificate=record["certificates"].get(winner),plan=record["plans"].get(winner))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case")
    group.add_argument("--config",type=Path)
    group.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    group.add_argument("--batch",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.worker or args.batch:
        e=_worker()
        inputs=json.load(sys.stdin)
        result=list(e.records(inputs)) if args.batch else e.solve_one(inputs)
        print(json.dumps(result,default=e.x.cm.serial,allow_nan=False))
        return
    if args.config:
        case=load(args.config)
    else:
        cases=registered_cases()
        case=cases.get(args.case)
        if case is None and "@" in args.case:
            name,temp=args.case.rsplit("@",1)
            if name in cases:
                case=dict(cases[name],limit_C=float(temp))
        if case is None:
            parser.error("Unknown case, use --config for an explicit input")
    raw=json.dumps(solve(case),allow_nan=False)
    if args.out:
        args.out.write_bytes(raw.encode())
    else:
        print(raw)


if __name__=="__main__":
    main()

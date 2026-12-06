"""Repeat isolated solves serially after the parallel quality screen."""
import json
import subprocess
import sys

from runner import OUT, evaluate_case

SESSIONS={"D1_25":("Default","Drop9800","Repeat2")}


def sample(tag,arm,rep):
    d=evaluate_case(arm,tag)
    return dict(tag=tag,arm=arm,rep=int(rep),status=d["status"],J=d["J"],winner=d["winner"],wall_s=d["wall_s"],
        first_safe_s=d["first_safe_s"],candidate_s=d["stages"].get("candidate"),
        refine_s=d["stages"].get("refine"),certificate_s=d["stages"].get("certificate"))


if __name__=="__main__":
    if len(sys.argv)==4:
        print(json.dumps(sample(*sys.argv[1:]),allow_nan=False))
    else:
        for tag,arms in SESSIONS.items():
            for rep in range(1,4):
                for arm in arms[rep-1:]+arms[:rep-1]:
                    dest=OUT/f"serial_{tag}_{arm}_{rep}.json"
                    if not dest.exists():
                        raw=subprocess.check_output([sys.executable,"-X","utf8",__file__,tag,arm,str(rep)])
                        dest.write_bytes(b"["+raw.strip()+b"]\n")
                        print(tag,arm,rep,flush=True)

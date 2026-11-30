"""Exercise the production collector and independently rebuild omitted neutral traces."""
from pathlib import Path
import shutil
import tempfile

import importlib.util

spec=importlib.util.spec_from_file_location("load_runner",Path(__file__).with_name("run.py"))
run=importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
from registered import LEVELS, REGISTRATION
from restore import read_archive, restore


def main():
    here = run.HERE
    proof = run.read_json(here/"config/admission.json")
    parent = Path(proof["root"]).resolve()
    assert parent.parent == run.ROOT and parent.name.startswith("preflight-")
    evidence = {}
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp)
        for pct in LEVELS:
            obj = REGISTRATION["NEUTRAL",pct]
            audit, tar = run.collect(parent/"live",obj,pct,output)
            data = read_archive(tar)
            rows = run.read_json(audit)
            by_arm = {r["arm"]:r for r in rows["steps"]}
            assert set(by_arm)==set(run.ARMS)
            for row in by_arm.values():
                assert f"traces/{row['plan']}.npz" not in data
                restore(data,row,obj)
            target = here/f"config/admission_D{pct}.tar.gz"
            shutil.copyfile(tar,target)
            evidence[str(pct)] = dict(sha256=run.sha256(target.read_bytes()).hexdigest(),
                bytes=target.stat().st_size, restored_methods=sorted(by_arm),
                certificates=len(rows["certificates"]), steps=len(rows["steps"]))
    run.dump(here/"config/archive_preflight.json",dict(passed=True,loads=evidence,
        raw_bytes=run.previous.bytes_used(parent),restored_traces=9))
    print("Archived neutral witnesses and independently recovered 9 traces")


if __name__=="__main__":
    main()

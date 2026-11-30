"""Exercise the published archive collector and independently restore omitted traces."""
import json
from pathlib import Path
import shutil
import tempfile

import run
from restore import read_archive, restore


def main():
    here = run.HERE
    fixture = here/"config/ambient_physics_fixture"
    proof = run.read_json(here/"config/admission.json")
    parent = Path(proof["root"]).resolve()
    assert parent.parent == run.ROOT and parent.name.startswith("preflight-")
    run.archive.REG = fixture
    obj = dict(id="NEUTRAL",case="NEUTRAL_LL_T35",word="LL",ambient=35,
               horizon_ticks=23010,requests=120,input="neutral.csv",
               input_sha256=run.sha256((fixture/"inputs/neutral.csv").read_bytes()).hexdigest())
    run.INPUTS["NEUTRAL"] = obj["input_sha256"]
    # The timed neutral gate uses the fixture hash, just as each formal cell
    # uses the frozen input identity. Pack the same receipts as written.
    base = parent/"live"
    evidence = {}
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp)
        for temp in run.TEMPS:
            aura,tar = run.collect(base,obj,temp,output)
            data = read_archive(tar)
            rows = run.read_json(aura)
            by_arm = {r["arm"]:r for r in rows["steps"]}
            assert set(by_arm)==set(run.ARMS)
            for row in by_arm.values():
                assert f"traces/{row['plan']}.npz" not in data
                restore(data,row,"LL",temp)
            target = here/f"config/admission_T{temp}.tar.gz"
            shutil.copyfile(tar,target)
            evidence[str(temp)] = dict(sha256=run.sha256(target.read_bytes()).hexdigest(),
                bytes=target.stat().st_size, restored_methods=sorted(by_arm),
                certificates=len(rows["certificates"]), steps=len(rows["steps"]))
    run.dump(here/"config/archive_preflight.json",dict(passed=True,temps=evidence,
        raw_bytes=run.previous.bytes_used(parent),restored_traces=9))
    print("Archived neutral witnesses and independently recovered 9 traces")


if __name__=="__main__":
    main()

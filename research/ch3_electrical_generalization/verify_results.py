"""Verify the archived 540 receipts, first safe witnesses and packet checksums."""

import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path

from electrical import HERE
from replay_pool import read_csv, read_json, write_json


def run(base, decode):
    index = read_json(base/"evidence_index.json")
    assert len(index["packets"])==len(index["worker_artifacts"])==27
    jobs = json.loads(gzip.decompress((base/"hosted_observations.json.gz").read_bytes()))
    observations = {}
    for j in jobs:
        lane = j["model"]+("-norm" if j["group"]=="normalized" else "")
        observations[lane] = {f"formal/{r['case']}/r{r['repeat']}-{r['method']}":r for r in j["trials"]}
    totals = dict(packets=0,certificates=0,receipts=0,first_safe_witnesses=0,optimization_pairs=0)
    sealed = base/"sealed"
    sealed.mkdir(parents=True,exist_ok=True)
    for entry in index["packets"]:
        name = entry["name"]
        path = sealed/(name+".json.gz")
        if decode:
            data = base64.b64decode("".join((base/"packets"/(name+".b64")).read_text().split()),validate=True)
            assert len(data)==entry["bytes"] and hashlib.sha256(data).hexdigest()==entry["sha256"]
            path.write_bytes(data)
        data = path.read_bytes()
        assert len(data)==entry["bytes"] and hashlib.sha256(data).hexdigest()==entry["sha256"]
        packet = json.loads(gzip.decompress(data))
        assert packet["model"]==name and len(packet["members"])==entry["members"]
        receipts,members = packet["receipts"],packet["members"]
        recorded = observations.get(name,{})
        assert recorded.keys()==receipts.keys() and len(receipts)==entry["receipts"]
        for key, row in recorded.items():
            receipt = receipts[key]
            assert (row["wall_s"],row["cpu_s"],row["stop"])==(receipt["wall"],receipt["cpu_s"],receipt["reason"])
            assert (receipt["bound"],receipt["arm"],receipt["rep"])==(60,row["method"],row["repeat"])
            if row["safe"]:
                trial = "witnesses/"+key.removeprefix("formal/")+"/"
                assert any(m["path"].startswith(trial) and m["path"].endswith(row["first_plan"])
                           and m["certificate"]["metrics"]["status"]=="SAFE" for m in members)
                totals["first_safe_witnesses"] += 1
        totals["packets"] += 1
        totals["certificates"] += len(members)
        totals["receipts"] += len(receipts)
        totals["optimization_pairs"] += sum(map(len,packet["optimization"].values()))
    prereg = read_csv(HERE/"matrix.csv")
    assert totals["receipts"]==len(prereg)==540
    assert sum(len(j["trials"]) for j in jobs)==540
    write_json(base/"release_verification.json",totals)
    print(json.dumps(totals),flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results",type=Path,required=True)
    p.add_argument("--decode",action="store_true")
    a = p.parse_args()
    run(a.results,a.decode)

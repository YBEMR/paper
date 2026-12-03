"""Check pinned inputs, reproduced native Orin cells, and cross-table invariants."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

from study import ROOT, LEGACY, TOL


def rows(path):
    opener = gzip.open(path, "rt", encoding="utf-8", newline="") if path.suffix==".gz" else path.open(encoding="utf-8", newline="")
    with opener as file:
        return list(csv.DictReader(file))


def verify(path):
    hashes=json.loads((LEGACY/"source_hashes.json").read_text(encoding="utf-8"))
    retained=0
    for name,record in hashes.items():
        artifact=LEGACY/name
        if artifact.is_file():
            data=artifact.read_bytes()
            assert hashlib.sha256(data).hexdigest()==record["sha256"]
            assert hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()==record["git_blob"]
            retained+=1
    assert retained==9
    native=rows(path/"native.csv")
    one=rows(path/"one_factor.csv.gz")
    crossed=rows(path/"crossed.csv.gz")
    fronts=rows(path/"pareto.csv.gz")
    assert len(native)==132 and len(one)==660 and len(crossed)==240
    assert sum(int(row["n_front"] or 0) for row in native)==len(fronts)
    prior=ROOT.with_name("jetson_orin_thermal_validation")/"results"/"steady_grid.csv.gz"
    key=lambda x:(float(x["ambient_c"]),int(x["b_rate"]),float(x["rpa_k_per_w"]))
    reference={key(r):r for r in rows(prior)
               if r["model"]=="tdg_equal" and float(r["alpha_per_k"])==0 and float(r["power_multiplier"])==1}
    count=0
    for r in native:
        if r["platform"]!="orin" or r["frequency_group"]!="all":
            continue
        rpa=.58 if r["case"]=="native" else float(r["case"].split("_")[-1])
        gold=reference[float(r["ambient_c"]),int(r["b_rate"]),rpa]
        assert int(r["domain"])==int(gold["n_domain"]) and int(r["safe_n"])==int(gold["n_safe"])
        assert r["status"]==gold["status"]
        assert abs(float(r["min_e_peak_c"])-float(gold["energy_hotspot_c"]))<1e-7
        assert abs(float(r["min_e_energy_j"])-float(gold["energy_energy_j"]))<1e-7
        count+=1
    assert count==27
    for row in one:
        if row["delta_gap_c"]:
            assert abs(float(row["energy_peak_gap_c"])-float(row["matched_native_gap_c"])-float(row["delta_gap_c"]))<TOL
    for group in range(0,len(crossed),4):
        bundle=crossed[group:group+4]
        assert [row["arm"] for row in bundle]==["00","01","10","11"]
        assert len({r["domain"] for r in bundle})==1
        if bundle[0]["interaction_gap_c"]:
            v=[float(r["energy_peak_gap_c"]) for r in bundle]
            assert abs((v[3]-v[2]-v[1]+v[0])-float(bundle[0]["interaction_gap_c"]))<TOL
    metrics=rows(path/"event_metrics.csv.gz")
    original=[r for r in metrics if r["model"]=="native" and r["reset"]=="False" and r["ordering"]=="archived"]
    assert len(original)==24 and sum(r["status"]=="safe" for r in original)==20
    args=dict(pinned_files_verified=retained, native_steady_rows=len(native), orin_frozen_rows_reproduced=count,
              one_factor_rows=len(one), crossed_rows=len(crossed), native_pareto_points=len(fronts),
              event_replays=len(metrics), native_frozen_event_replays=len(original))
    (path/"audit.json").write_text(json.dumps(args,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(args)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results",type=Path,default=ROOT/"results")
    verify(parser.parse_args().results)

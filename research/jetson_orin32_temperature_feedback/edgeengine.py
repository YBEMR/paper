"""Validate EdgeEngine's frozen TX2 blobs and pair GPU rail observations."""

import argparse
import base64
from collections import defaultdict
from hashlib import sha1
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from common import OUT, REG, save, write

EDGE = "https://raw.githubusercontent.com/DependableSystemsLab/EdgeEngine/"
FIELDS = ("benchmark","warmup_iterations","num_observations","control_scenario","core_affinity",
          "num_isolated_cores","threads","save_experiment_data","experiment_notes","rme","confidence_lvl",
          "block_size","block_runtime","timing_method","metric","batch_size","dvfs_config")


def summarize(rows):
    slopes = np.array([r["slope_w_k"] for r in rows])
    return dict(n=len(slopes),positive=int((slopes>0).sum()),mean=float(slopes.mean()),
        q05=float(np.quantile(slopes,.05)),q25=float(np.quantile(slopes,.25)),
        median=float(np.median(slopes)),q75=float(np.quantile(slopes,.75)),
        q95=float(np.quantile(slopes,.95)),min=float(slopes.min()),max=float(slopes.max()),
        alt_full_sample_median=float(np.median([r["slope_all_samples_w_k"] for r in rows])),
        alt_plateau_median=float(np.median([r["slope_tail_median_w_k"] for r in rows])),
        temp_delta_median_k=float(np.median([r["delta_t_k"] for r in rows])))


def run(raw):
    manifest_path=OUT/"edgeengine_sources.json"
    items=json.loads(((raw/"edge_manifest.json") if raw else manifest_path).read_text(encoding="utf8"))
    by_key=defaultdict(dict)
    manifest=[]
    for item in items:
        rel=item["path"]
        if raw:
            contents=base64.b64decode((raw/item["local"]).read_text(encoding="utf8"))
        else:
            with urlopen(f"{EDGE}{REG['edge_commit']}/{rel}",timeout=25) as r:
                contents=r.read()
        assert len(contents)==item["size"]
        assert sha1(f"blob {len(contents)}\0".encode()+contents).hexdigest()==item["sha"],rel
        entries=json.loads(contents)
        network,ambient=rel.split("/")[1:3]
        manifest.append({k:item[k] for k in ("path","sha","size")} | dict(rows=len(entries),commit=REG["edge_commit"]))
        for i,r in enumerate(entries,1):
            assert r["benchmark"]==network
            key=json.dumps({k:r[k] for k in FIELDS},sort_keys=True,separators=(",",":"))
            assert ambient not in by_key[key], (rel,i)
            by_key[key][ambient]=(r,rel,i)
    observed=[]
    gpu=defaultdict(list)
    app=defaultdict(list)
    for key, runs in sorted(by_key.items()):
        assert set(runs)=={"25","70"}
        cold,cfile,ci=runs["25"]
        hot,hfile,hi=runs["70"]
        s0,s1=[r["power_readings"]["p_gpu"] for r in (cold,hot)]
        assert min(len(s0),len(s1))>=6
        t=[]
        for r in (cold,hot):
            t.append(tuple(r["temperature"][k]["gpu"] for k in ("before","after")))
        dt=np.mean(t[1])-np.mean(t[0])
        assert dt>0
        w0,w1=map(lambda x:float(np.mean(x[4:-1])),(s0,s1))
        meta=json.loads(key)
        freq=meta.pop("dvfs_config")
        data=dict(task=cold["benchmark"],cpu_mhz=freq["cpu_freq"]/1000,gpu_mhz=freq["gpu_freq"]/1e6,
                  emc_mhz=freq["memory_freq"]/1e6,config=json.dumps(meta,separators=(",",":")),
                  cold_blob=cfile,cold_row=ci,hot_blob=hfile,hot_row=hi,
                  cold_t_before_c=t[0][0],cold_t_after_c=t[0][1],hot_t_before_c=t[1][0],hot_t_after_c=t[1][1],
                  cold_gpu_samples=json.dumps(s0,separators=(",",":")),hot_gpu_samples=json.dumps(s1,separators=(",",":")),
                  cold_gpu_runtime_ms=float(np.median(cold["runtime_ms"])),
                  hot_gpu_runtime_ms=float(np.median(hot["runtime_ms"])),
                  cold_gpu_w=w0,hot_gpu_w=w1,delta_t_k=float(dt),delta_p_w=w1-w0,slope_w_k=float((w1-w0)/dt),
                  slope_all_samples_w_k=float((np.mean(s1)-np.mean(s0))/dt),
                  slope_tail_median_w_k=float((np.median(s1[4:-1])-np.median(s0[4:-1]))/dt))
        observed.append(data)
        gpu[data["task"],data["gpu_mhz"]].append(data)
        app[data["task"]].append(data)
    assert len(observed)==900 and all(len(x)==450 for x in app.values())
    assert len(gpu)==20 and all(len(x)==45 for x in gpu.values())
    write(manifest_path,manifest)
    save(OUT/"edgeengine_pairs.csv.gz",observed)
    save(OUT/"edgeengine_opp_slopes.csv", [dict(task=k[0],gpu_mhz=k[1])|summarize(v) for k,v in sorted(gpu.items())])
    data={k:summarize(v) for k,v in app.items()}
    write(OUT/"edgeengine_summary.json",data)
    print(json.dumps(data,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw-base64",type=Path)
    run(p.parse_args().raw_base64)

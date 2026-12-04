"""Reconstruct the final schedules and check the complete research archive."""
from functools import lru_cache
from hashlib import sha1,sha256
from importlib.metadata import version
from itertools import product
import platform
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
from PIL import Image

from campaign import ARMS, clock_work, may_be_safe
from cross_validation import Replay, csv_rows, decode, read, save, write
from network import HERE, OUT, REG, Plant, catalog
from replay_study import electrical


@lru_cache(None)
def witness(name,flow,recipe,adopted,thermal):
    base,_,phases=electrical()
    net=catalog()[0][name]
    plant=Plant(base,net,35)
    replay=Replay(base,phases[flow])
    schedule=replay.make(decode(recipe))
    end=replay.horizon+replay.tail
    if adopted=="refinement":
        reading,schedule,routes=clock_work(plant,schedule,end,thermal)
        assert schedule is not None and may_be_safe(reading)
    else:
        routes=None
    led=plant.slices(replay,schedule,0,end)
    _,reading,_,_,_=plant.qualify(led)
    reference=plant.independent(led)
    assert reading["status"]==reference["status"]=="safe"
    assert abs(reading["energy_j"]-reference["energy_j"])<2e-6
    key=sha256()
    for a in (schedule.stream.release,schedule.stream.deadline,schedule.mapped,
              schedule.start,schedule.end,schedule.watts,np.asarray(schedule.switches)):
        raw=np.ascontiguousarray(a,dtype="<f8")
        key.update(repr(raw.shape).encode())
        key.update(raw.tobytes())
    return reading|dict(schedule_sha256=key.hexdigest(), requests=len(schedule.mapped),
                        gpu_count=int(sum(schedule.mapped==0)),switches=len(schedule.switches),
                        gpu_path="/".join(map(str,routes[0])) if routes else None,
                        dla_path="/".join(map(str,routes[1])) if routes else None,
                        independent_energy_difference_J=abs(reading["energy_j"]-reference["energy_j"]))


def run():
    checked={}
    for path,want in REG["frozen_blob_checks"].items():
        raw=(HERE.parent/path).read_bytes()
        raw=raw if path.endswith(".gz") else raw.replace(b"\r\n",b"\n")
        actual=sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
        assert actual==want,(path,actual,want)
        checked[path]=actual
    nets,failed=catalog()
    count=read(OUT/"catalog_counts.json")
    assert count["joint_valid"]+count["joint_rejected"]==36
    states=[]
    for net in nets.values():
        net.test()
        resistance=np.linalg.inv(net.g)
        np.testing.assert_allclose(net.g@resistance,np.eye(len(net.g)),rtol=0,atol=5e-12)
        for a,b in product(range(len(net.labels)),repeat=2):
            states.append(dict(model=net.name,receiving_node=net.labels[a],source=net.labels[b],
                               thermal_resistance_K_W=resistance[a,b]))
    save(OUT/"state_resistance_matrices.csv.gz",states)
    independent=pd.read_csv(OUT/"independent_topology.csv.gz")
    assert independent.primary_status.equals(independent.independent_status)
    fixed=pd.concat([pd.read_csv(OUT/f"fixed_{x}.csv.gz") for x in ("topology","parameters","supplement")])
    long=pd.read_csv(OUT/"long_runs.csv.gz")
    dp=pd.read_csv(OUT/"dp_fixtures.csv")
    pair=pd.read_csv(OUT/"algorithm_pairs.csv.gz")
    run=pd.read_csv(OUT/"algorithm.csv.gz")
    assert not run.duplicated(["model","arm","flow","rep"]).any()
    selection=read(OUT/"algorithm_selection.json")
    assert set(run.model)==set(selection["models"])
    assert len(run)==len(selection["models"])*len(REG["selection"]["scenarios"])*REG["selection"]["repeats"]*len(ARMS)
    safe=run[run.safe]
    assert safe.first_s.notna().all() and safe.first_s.le(safe.budget_s).all()
    assert pair.common_safe.eq(pair.full_safe&pair.other_safe).all()
    endpoint=[]
    for row in csv_rows(OUT/"algorithm.csv.gz"):
        if row["safe"]!="True":
            continue
        actual=witness(row["model"],row["flow"],row["seed_recipe"],row["adopted"],row["arm"]!="ordinary_dp")
        assert abs(float(row["energy_j"])-actual["energy_j"])<2e-6, (row,actual)
        endpoint.append({k:row[k] for k in ("model","flow","arm","rep","adopted","seed_recipe")}|actual)
    save(OUT/"algorithm_certificates.csv.gz",endpoint)
    figures=[]
    for lang in ("zh","en"):
        for index in range(1,8):
            base,=sorted((OUT/"figures").glob(f"{index:02d}_*_{lang}.png"))
            svg=base.with_suffix(".svg")
            root=ET.parse(svg).getroot()
            assert root.tag.endswith("svg")
            with Image.open(base) as pic:
                pic.verify()
            with Image.open(base) as pic:
                assert min(pic.size)>=850
                figures.append(dict(png=base.name,svg=svg.name,width_px=pic.width,height_px=pic.height))
    metrics=dict(version=platform.python_version(),
                 dependencies={x:version(x) for x in ("numpy","scipy","numba","pandas","matplotlib","psutil")},
                 frozen_blobs=checked, physical_models=len(nets), failed_constructions=len(failed),
                 fixed_records=len(fixed), long_records=len(long), dp_fixtures=len(dp), algorithm_runs=len(run),
                 rerendered_final_certificates=len(endpoint),
                 fixed_max_balance_J=float(fixed.balance_j.max()),
                 long_max_balance_J=float(long.balance_j.max()),
                 independent_fixed_max_energy_difference_J=float(independent.energy_abs_error_J.max()),
                 dp_max_score_accounting_difference_J=float(dp.score_accounting_abs_J.max()),
                 algorithm_longest_s=float(run.elapsed_s.max()),figures=figures)
    write(OUT/"validation.json",metrics)
    print({k:v for k,v in metrics.items() if k not in ("figures","frozen_blobs")},flush=True)


if __name__=="__main__":
    run()

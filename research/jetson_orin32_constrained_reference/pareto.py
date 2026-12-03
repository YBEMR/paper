"""Free-standing decoder for the complete Pareto archive."""

import argparse
import base64
from pathlib import Path

import numpy as np

from audit import csv_rows
from platform32 import Electrical, REG, RESULTS, heat_net
from steady import electrothermal, point


def pack(indices,size):
    bits=np.zeros(size,dtype=np.uint8)
    bits[indices]=1
    return base64.b64encode(np.packbits(bits).tobytes()).decode("ascii")


def unpack(encoded,size):
    return np.flatnonzero(np.unpackbits(np.frombuffer(base64.b64decode(encoded),dtype=np.uint8),count=size))


def expand(path, load=None, scope=None, ambient=None, rpa=None, timing=None, thermal=None, fallback=None, bypass=None):
    current=None
    for row in csv_rows(path):
        if ((load is not None and int(row["b_per_s"])!=load)
            or (scope is not None and row["scope"]!=scope)
            or (ambient is not None and float(row["ambient_c"])!=ambient)
            or (rpa is not None and float(row["rpa"])!=rpa)
            or (timing is not None and row["timing"]!=timing)
            or (thermal is not None and row["thermal"]!=thermal)
            or (fallback is not None and int(row["fallback"])!=fallback)
            or (bypass is not None and float(row["bypass"])!=bypass)):
            continue
        key=(row["mode"],row["power"],row["timing"],bool(int(row["fallback"])),int(row["b_per_s"]))
        if key!=current:
            el=Electrical(*key[:-1])
            grid=el.capacity(key[-1])
            current=key
        if int(row["count"])==0:
            continue
        ids=unpack(row["mask"],int(row["domain_size"]))
        assert len(ids)==int(row["count"]) and len(grid["gpu"])==int(row["domain_size"])
        net=heat_net(row["thermal"],float(row["rpa"]),float(row["ambient_c"]))
        en,t,_=electrothermal(el,grid,ids,net,float(row["bypass"]))
        fields={k:v for k,v in row.items() if k not in ("mask","count","domain_size")}
        for index in np.lexsort((t[:,:3].max(axis=1),en)):
            yield dict(**fields,**point(grid,ids[index],en[index],t[index]))


if __name__=="__main__":
    from platform32 import save
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=REG["modes"])
    p.add_argument("power",choices=REG["power_cases"])
    p.add_argument("--results",type=Path,default=RESULTS)
    p.add_argument("--out",type=Path,default=Path.cwd())
    p.add_argument("--load",type=int)
    p.add_argument("--scope")
    p.add_argument("--ambient",type=float)
    p.add_argument("--rpa",type=float)
    p.add_argument("--timing")
    p.add_argument("--thermal")
    p.add_argument("--fallback",type=int,choices=(0,1))
    p.add_argument("--bypass",type=float)
    a=p.parse_args()
    rows=expand(a.results/f"front_{a.mode}_{a.power}.csv.gz",a.load,a.scope,a.ambient,
                a.rpa,a.timing,a.thermal,a.fallback,a.bypass)
    save(a.out,f"pareto_points_{a.mode}_{a.power}",rows,True)

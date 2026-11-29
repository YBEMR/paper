"""Freeze the exact OPP frequencies and integer service times used in offline diagnostics."""
import csv
import hashlib
import io
import subprocess
from fractions import Fraction
from deadline_data import HERE,json_out,save_table

REF="423c9417f3085be7e7f9f78280f3bc52690efaa2"
ROOT="research/m1_transient_thermal_quota_20261126/frozen/p1/config/"


def main():
    rows=[]
    sources={}
    for filename in ("cpu_npu_profiles.csv","gpu_profiles.csv"):
        path=ROOT+filename
        raw=subprocess.check_output(["git","-C",str(HERE.parents[1]),"show",REF+":"+path])
        sources[path]=hashlib.sha256(raw).hexdigest()
        for item in csv.DictReader(io.StringIO(raw.decode())):
            domain=item.get("domain","gpu")
            ghz=Fraction(item["GHz"]) if domain!="gpu" else Fraction(item["MHz"])/1000
            rows.append(dict(stage=item["stage"],domain=domain,opp_index=int(item["k"]),
                             frequency_GHz_exact=str(ghz),duration_ticks=int(item["ticks"])))
    save_table(HERE/"config/diagnostic_profiles.csv",rows,("stage","domain","opp_index","frequency_GHz_exact","duration_ticks"))
    json_out(HERE/"config/diagnostic_profile_sources.json",dict(commit=REF,sources=sources))


if __name__=="__main__":
    main()


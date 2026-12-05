"""Optional public-source refresh. Normalized extracts are already archived."""
import csv
import gzip
from hashlib import sha1
import io
import json
from pathlib import Path
from statistics import mean,median
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent
META=json.loads((HERE/"edgeengine_sources.json").read_text(encoding="utf-8-sig"))
FIELDS=("model","ambient_C","path","record","batch","cpu_khz","gpu_hz","emc_hz","runtime_ms",
        "gpu_before_C","gpu_after_C","p_all_W","p_gpu_W","p_cpu_W","p_soc_W","p_ddr_W")


def fetch():
    output=io.StringIO()
    out=csv.writer(output,lineterminator="\n")
    out.writerow(FIELDS)
    for f in META["sources"]:
        url=f'https://raw.githubusercontent.com/DependableSystemsLab/EdgeEngine/{f["ref"]}/{f["path"]}'
        with urlopen(url,timeout=35) as handle:
            raw=handle.read()
        git_hash=sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
        assert git_hash==f["git_blob"]
        _,task,ambient,_=f["path"].split("/")
        records=json.loads(raw)
        assert f["records"]==len(records)
        for n,r in enumerate(records):
            t=r["temperature"]
            d=r["dvfs_config"]
            rails=[r["power_readings"].get(k,[])[4:-1] for k in ("p_all","p_gpu","p_cpu","p_soc","p_ddr")]
            out.writerow([task,ambient,f["path"],n,r["batch_size"],d["cpu_freq"],d["gpu_freq"],
                          d["memory_freq"],median(r["runtime_ms"]) if r["runtime_ms"] else None,
                          t["before"]["gpu"],t["after"]["gpu"],*[mean(w) if w else None for w in rails]])
    return output.getvalue()


if __name__=="__main__":
    candidate=fetch()
    gz=HERE/"edgeengine_measurements.csv.gz"
    # Compare numerical content without replacing archived evidence.
    with gzip.open(gz,"rt",encoding="utf-8-sig") as src:
        original=list(csv.reader(src))
    refreshed=list(csv.reader(io.StringIO(candidate)))
    assert len(original)==len(refreshed)
    assert original[0]==refreshed[0]
    for left,right in zip(original[1:],refreshed[1:]):
        assert left[:8]==right[:8]
        for a,b in zip(left[8:],right[8:]):
            assert (not a and not b) or abs(float(a)-float(b))<1e-9
    print(len(refreshed)-1,"verified source observations")

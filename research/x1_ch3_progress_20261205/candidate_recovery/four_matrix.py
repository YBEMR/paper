"""Evaluate the fixed combined challenger on the remaining formal four-class matrix."""
import csv
import subprocess
from concurrent.futures import ThreadPoolExecutor
from candidates import HERE,PROJECT,Study,candidates,source,read,write,x,sys
from runtime import COMP


def worker(cid):
    if (HERE/"results"/f"candidate_{cid}.json.gz").exists():
        return
    path=HERE/"results"/f"matrix_{cid}.json.gz"
    if path.exists():
        return
    old=read(source(cid))
    if not old["methods"]["Proposed"]["winner"]:
        # Skip only the registered two-request infeasibility proof.
        assert cid=="tight"
        return
    study=Study(old["case"],old)
    assert x.schedule_hash(study.j)==old["jobs_hash"] and study.h["safe"]
    arm=candidates(study,"Combined")
    write(path,dict(case=old["case"],jobs_hash=old["jobs_hash"],arms={"Combined":arm}))
    print(cid,arm["certificates"].get(arm["winner"],{}).get("J"),flush=True)


if __name__=="__main__":
    if len(sys.argv)>1:
        worker(sys.argv[1])
    else:
        group=[r["case"] for r in csv.DictReader((COMP/"registered.csv").open())
               if r["arm"]=="Proposed" and r["classes"]=="4"]
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda k:subprocess.run([sys.executable,"-u",__file__,k],check=True),group))

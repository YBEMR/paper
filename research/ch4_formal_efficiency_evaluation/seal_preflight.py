"""Save neutral physical witnesses and clean the verified, private preflight output."""
from pathlib import Path
import shutil
import tarfile
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"ch3_formal_energy_evaluation"))

from archive_light import add, checked, records, read_json, digest, HERE


def main():
    proof=read_json(HERE/"config/admission.json")
    source=Path(proof["root"]).resolve()
    assert source.parent==Path.home()/"ch4_formal_efficiency_20261130_v1"
    assert source.name.startswith("preflight-") and source.is_dir()
    artifacts={}
    verified=0
    for arm,item in proof["cells"].items():
        folder=source/"admission"/arm
        obj=dict(requests=120,horizon_ticks=23010)
        target=item["first"]["plan"]
        for stream in ("search","early","refine"):
            for event in records(folder/(stream+".jsonl")):
                if event["event"]!="certificate":continue
                point=event["point"]
                stage="search/physical" if stream=="search" else event["stage"]
                path=folder/stage/"evidence/NEUTRAL_LL_T35"/point["plan"]
                plan,cert,_,_=checked(path,point,obj)
                verified+=1
                if (stream=="search" and point["plan"]==target) or (
                    stream!="search" and point["status"]=="SAFE" and stream not in
                    {k.split("/")[1] for k in artifacts if k.startswith(arm+"/")}):
                    artifacts[f"{arm}/{stream}/plan.json"]=plan
                    artifacts[f"{arm}/{stream}/certificate.json"]=cert
        assert f"{arm}/search/plan.json" in artifacts
        artifacts[f"{arm}/input.csv"]=(folder/"registration/inputs/test.csv").read_bytes()
        artifacts[f"{arm}/receipt.json"]=(folder/"receipt.json").read_bytes()
    out=HERE/"config/admission_evidence.tar.gz"
    manifest={k:digest(v) for k,v in artifacts.items()}
    with tarfile.open(out,"x:gz",compresslevel=5) as t:
        for k,v in sorted(artifacts.items()):add(t,k,v)
        add(t,"index.json",json.dumps(manifest,sort_keys=True).encode())
    with tarfile.open(out,"r:gz") as t:
        assert {m.name:digest(t.extractfile(m).read()) for m in t if m.name!="index.json"}==manifest
    raw=sum(x.stat().st_blocks*512 for x in source.rglob("*") if x.is_file())
    ledger=HERE/"results/storage_ledger.json"
    info=read_json(ledger)
    info.update(preflight_verified_certificates=verified,preflight_raw_bytes=raw,
        preflight_kept_bytes=out.stat().st_size,preflight_kept_sha256=digest(out.read_bytes()))
    shutil.rmtree(source)
    info["preflight_cleaned_raw_bytes"]=raw
    ledger.write_bytes((json.dumps(info,indent=2,ensure_ascii=False)+"\n").encode())
    print("Neutral archive verified and cleaned",verified,raw,flush=True)


if __name__=="__main__":
    main()

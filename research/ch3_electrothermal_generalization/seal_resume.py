"""Seal new trial receipts and representative physical witnesses from hosted artifacts."""

import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import tarfile


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def json_file(path):
    return json.loads(path.read_bytes())


def normalize(member):
    member.uid = member.gid = 0
    member.uname = member.gname = ""
    member.mtime = 0
    return member


def compress(output, root, members):
    with output.open("xb") as stream, gzip.GzipFile(filename="",fileobj=stream,mode="wb",mtime=0) as compressed:
        with tarfile.open(fileobj=compressed,mode="w|") as archive:
            for file in sorted(members):
                archive.add(file,arcname=file.relative_to(root).as_posix(),recursive=False,filter=normalize)
    assert output.stat().st_size<95*1024**2
    return dict(name=output.name, bytes=output.stat().st_size, sha256=sha(output), entries=len(members))


def collect(sources, manifest, output):
    with manifest.open(newline="",encoding="utf-8") as stream:
        expected = {(r["model"],r["case"],r["method"],r["repeat"]) for r in csv.DictReader(stream)
                    if r["execution"]=="unissued"}
    observed, records = set(), []
    output.mkdir(parents=True,exist_ok=False)
    for path in sorted(sources.glob("formal-*")):
        parts = path.name.split("-")
        assert len(parts)==3 and parts[1] in ("native","extended")
        name = parts[2]
        receipt = path/"runtime_account.json"
        with (path/"cells.csv").open(newline="",encoding="utf-8") as stream:
            cells = list(csv.DictReader(stream))
        assert len(cells)==json_file(receipt)["count"]==24 and json_file(receipt)["model"]==name
        declared = {(r["model"],r["case"],r["method"],r["repeat"]) for r in cells}
        assert len(declared)==24 and declared<=expected and not (declared&observed)
        observed |= declared
        folders = sorted(path.glob("formal/*/*/receipt.json"))
        assert len(folders)==24
        for row in cells:
            stem = f"r{row['repeat']}-{row['method']}"
            sub = path/"formal"/row["case"]/stem
            assert (sub/"metric_events.json.gz").is_file()
            assert json_file(sub/"receipt.json")["reason"]==row["stop"]
            if row["safe"]=="1":
                assert any((w/"plan.json").is_file() and (w/"certificate.json").is_file() and
                           (w/"trace.npz").is_file()
                           for w in (path/"witnesses"/row["case"]/stem).rglob(row["first_plan"]))
        general = [receipt,path/"domain_admission.json",path/"cells.csv",path/"issued.lock"]
        general.extend(p for p in (path/"preparation").glob("*.json") if p.is_file())
        files = list((path/"formal").rglob("*"))
        audit = [p for p in files if p.is_file() and (p.name in (
            "receipt.json","metric.json","metric_events.json.gz","stderr.log")
            or p.name.endswith("-matched-beam.csv"))]
        representatives = defaultdict(list)
        for row in cells:
            representatives[row["case"],row["method"]].append(row)
        physics = []
        for (case,method),three in sorted(representatives.items()):
            for row in sorted(three,key=lambda r:(r["safe"]!="1",int(r["repeat"]))):
                available = path/"witnesses"/case/f"r{row['repeat']}-{method}"
                choices = sorted(p.parent for p in available.rglob("certificate.json"))
                if row["safe"]=="1":
                    chosen = [p for p in choices if p.name in (row["first_plan"],row["best_plan"])]
                else:
                    chosen = choices[:1]
                if chosen:
                    physics.extend(p/name for p in chosen for name in ("plan.json","certificate.json","trace.npz"))
                    break
        records += [dict(model=name,role="audit",**compress(output/f"{name}_audit.tar.gz",path,general+audit))]
        if physics:
            observed_witnesses = {str(p.parent) for p in physics if p.name=="certificate.json"}
            records += [dict(model=name,role="witnesses",witnesses=len(observed_witnesses),
                             **compress(output/f"{name}_witnesses.tar.gz",path,physics))]
    assert len(observed)==len(expected)==312
    (output/"manifest.json").write_text(json.dumps(dict(formal_cells=len(observed),
        witness_rule="First safe repeat for each model/flow/method, otherwise the first repeat with an available HOT witness.",
        archives=records),indent=2)+"\n")
    print(f"Sealed {len(records)} archives for {len(observed)} formal receipts.",flush=True)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("sources","matrix","output"):
        cli.add_argument("--"+n,type=Path,required=True)
    args = cli.parse_args()
    collect(args.sources,args.matrix,args.output)

"""Verify the published checksums, file formats, and consistency of trial counts."""

from collections import Counter
import csv
import gzip
import hashlib
from xml.etree import ElementTree

from PIL import Image

from replay_pool import HERE, read_csv, read_json


OUT = HERE/"results"


def verify():
    manifest = (HERE/"SHA256SUMS").read_text(encoding="utf-8").splitlines()
    for row in manifest:
        expected,name = row.split("  ",1)
        path = HERE/name
        assert hashlib.sha256(path.read_bytes()).hexdigest()==expected, name
        if path.suffix==".svg":
            assert ElementTree.parse(path).getroot().tag.endswith("}svg")
        if path.suffix==".png":
            with Image.open(path) as figure:
                assert figure.format=="PNG" and abs(figure.info["dpi"][0]-320)<1
                figure.verify()
    figures = tuple((OUT/"figures").glob("*"))
    assert Counter(p.suffix for p in figures)=={".svg":12,".png":12}
    assert len({p.stem.rsplit("_",1)[0] for p in figures})==6
    models = read_json(OUT/"physical.json")
    assert len(models)==14 and all(row["valid"] for row in models.values())
    matrix = read_csv(OUT/"formal_matrix.csv")
    assert len({(r["model"],r["case"],r["method"],r["repeat"]) for r in matrix})==348
    assert Counter(r["execution"] for r in matrix)=={"historical_reuse":36,"unissued":312}
    summary = read_csv(OUT/"pool_summary.csv")
    index = {(r["model"],r["case"]):r for r in summary}
    assert len(index)==56
    results = Counter()
    for file in sorted((OUT/"details/replay").glob("*.csv.gz")):
        with gzip.open(file,"rt",encoding="utf-8",newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len({(r["model"],r["case"],r["plan"]) for r in rows})==1321
        results.update((r["model"],r["case"],r["status"]) for r in rows)
    for (model,case),r in index.items():
        counts = [results[model,case,s] for s in ("SAFE","HOT","OUT_OF_MODEL","UNRESOLVED")]
        assert counts==[int(r[k]) for k in ("safe","hot","out_of_model","unresolved")]
        assert sum(counts)==int(r["pool"])
    assert sum(results.values())==18494
    history = read_csv(OUT/"historical_dp_pairs.csv")
    complete = [r for r in history if r["both_certified"]=="1"]
    assert len(history)==28 and len(complete)==20
    assert len({r["starting_plan"] for r in complete})==9
    assert Counter((r["thermal_status"],r["reference_status"]) for r in complete)=={
        ("SAFE","SAFE"):11, ("SAFE","HOT"):6, ("HOT","HOT"):3}
    figures_en = sum(p.stem.endswith("_en") for p in figures)
    assert figures_en==len(figures)-figures_en==12
    print(f"Verified {len(manifest)} files, {len(figures)} figures, {len(index)} model/flow conditions.")


if __name__=="__main__":
    verify()

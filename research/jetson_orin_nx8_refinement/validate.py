"""Check archived evidence, shape, receipts and figures before publication."""
import ast
from collections import Counter
from hashlib import sha1,sha256
import json
import re
import xml.etree.ElementTree as ET

from PIL import Image,ImageDraw,ImageOps

from common import BASE,HERE,OUT,dump_json,read_csv

def main():
    published=OUT/"figures"
    raw=read_csv(OUT/"continuous.csv.gz")
    physical=read_csv(OUT/"physical.csv")
    sensitivity=read_csv(OUT/"physical_stability.csv")
    timing=read_csv(OUT/"timing.csv.gz")
    steady=read_csv(OUT/"steady_screen.csv.gz")
    algorithm=read_csv(OUT/"algorithm.csv")
    pairs=read_csv(OUT/"algorithm_pairs.csv")
    independent=read_csv(OUT/"algorithm_certificates.csv")
    native=read_csv(OUT/"native_equivalence.csv")
    for p in HERE.glob("*.py"):
        ast.parse(p.read_text(encoding="utf8"),str(p))
    assert len(physical)==20 and len(sensitivity)==720
    assert len(steady)==8928 and len(timing)==157 and len(raw)==3476
    assert len(algorithm)==36 and len(pairs)==24 and len(independent)==4 and len(native)==6
    assert all(x["timing"]=="pass" and float(x["slack_ms"])>=0 for x in timing)
    assert all(float(x["hotspot_lo_C"])<=float(x["hotspot_hi_C"]) for x in raw)
    assert all(float(x["elapsed_s"])<=float(x["budget_s"]) for x in algorithm)
    assert all(x["classification"]=="safe" and float(x["energy_abs_J"])<1e-7 for x in independent)
    assert max(float(x["error_J"]) for x in native)<1e-10
    expected={"models.py":"1e8ebc401be684e02b1405756debdc05b2cc3066",
              "study.py":"af3c92d2ca1d788d4560e641b0faa8833b67a59a"}
    for path,digest in expected.items():
        data=(BASE/path).read_bytes()
        assert sha1(("blob "+str(len(data))+"\0").encode()+data).hexdigest()==digest
    fixed=json.loads((OUT/"algorithm_selection.json").read_text(encoding="utf8"))
    assert sha256((HERE/"REGISTRATION.json").read_bytes()).hexdigest()==fixed["protocol_sha256"]
    assert all(sha256((OUT/f).read_bytes()).hexdigest()==digest for f,digest in fixed["evidence_sha256"].items())
    for p in HERE.glob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf8")):
            if not target.startswith("https://"):
                assert (HERE/target).exists(),(p,target)
    png=sorted(published.glob("*.png"))
    svg=sorted(published.glob("*.svg"))
    assert len(png)==len(svg)==14
    for p in svg:
        assert ET.parse(p).getroot().tag.endswith("svg")
        assert not any(s.endswith(b" ") for s in p.read_bytes().splitlines())
    sheet=Image.new("RGB",(1500,7*335),"#e8ecf0")
    for i in range(7):
        for j,lang in enumerate(("zh","en")):
            p=next(f for f in png if f.name.startswith(f"{i+1:02}") and f.name.endswith(lang+".png"))
            with Image.open(p) as f:
                assert f.width>=1500 and f.height>=690
                f.verify()
            with Image.open(p) as f:
                sample=ImageOps.contain(f.convert("RGB"),(730,304))
            sheet.paste(sample,(j*750+(750-sample.width)//2,i*335+23))
            ImageDraw.Draw(sheet).text((j*750+12,i*335+5),p.name,fill="black")
    work=OUT/".mpl"
    work.mkdir(exist_ok=True)
    sheet.save(work/"overview.jpg",quality=90)
    metrics=dict(physical_models=len(physical),stability_checks=len(sensitivity),steady_cells=len(steady),
        timing_receipts=len(timing),continuous_receipts=len(raw),algorithm_runs=len(algorithm),algorithm_pair_rows=len(pairs),
        independent_continuous=sum(x["independent"]=="True" for x in raw),independent_adapted=len(independent),
        native_gate_paths=sum(int(x["feasible_paths"]) for x in native),
        max_abs_balance_J=max(abs(float(x["balance_J"])) for x in raw),
        max_thermal_bound_width_C=max(float(x["hotspot_hi_C"])-float(x["hotspot_lo_C"]) for x in raw),
        png=len(png),svg=len(svg),durations=dict(Counter(x["duration_s"] for x in raw)))
    dump_json("validation.json",metrics)
    print(metrics)

if __name__=="__main__":
    main()

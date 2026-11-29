"""Independently render every SVG, verify the release inputs and compare bilingual proofs."""
import csv
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import verify_figures as audit
from formal_data import ARMS, CASES
from figure_load_data import GROUPS,LEVELS,OUT,TYPICAL

base_sheet=audit.proof_sheet


def expected():
    flows=[o["id"] for o in CASES]
    names={"08_anytime_outcomes",*(f"03_paired_savings_{a}" for a in ARMS[1:])}
    for group in ("main","aux"):
        names.update([f"04_coverage_{group}",f"05_peak_safe_{group}",f"05_peak_failed_{group}",f"08_anytime_coverage_{group}"])
        for prefix in ("01_system_energy","02_per_request_energy"):
            names.add(prefix+"_fixed_"+group)
            for i in range(0,len(flows),4):names.add(f"{prefix}_{group}_{flows[i]}_{flows[i+3]}")
        for c in TYPICAL:
            names.update([f"06_components_total_{c}",f"06_components_per_request_{c}",
                          f"07_thermal_{c}_{group}",f"08_anytime_{c}_{group}"])
    with (OUT/"tables/representatives.csv").open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if r["case"] in TYPICAL and r["plan"]:
                names.update(f"07_schedule_{r['case']}_{r['arm']}_{view}" for view in ("full","detail"))
    return names


def load_proofs(proofs,dest,lang):
    base_sheet(proofs,dest,lang+("_svg_color" if lang=="zh" else "_svg_gray"))
    other=[]
    for stem,_ in proofs:
        with Image.open(OUT/"figures"/lang/(stem+".png")) as image:
            image.thumbnail((580,580),Image.Resampling.LANCZOS)
            other.append((stem,image.convert("L" if lang=="zh" else "RGB")))
    base_sheet(other,dest,lang+("_png_gray" if lang=="zh" else "_png_color"))


def semantic_parity():
    start=time.perf_counter();cpu=time.process_time()
    with (OUT/"tables/representatives.csv").open(encoding="utf-8-sig",newline="") as f:
        plans={(int(r["load_pct"]),r["case"],r["arm"]):bool(r["plan"]) for r in csv.DictReader(f)}
    ns="{http://www.w3.org/2000/svg}"
    count=0;fixed=0;missing=0;pair_pages=0
    for stem in sorted(expected()):
        axes=[];cells=[]
        for lang in ("zh","en"):
            root=ET.parse(OUT/"figures"/lang/(stem+".svg")).getroot()
            texts=["".join(x.itertext()).strip() for x in root.iter(ns+"text")]
            axes.append(sum(bool(re.fullmatch(r"axes_\d+",g.get("id",""))) for g in root.iter(ns+"g")))
            if "_fixed_" in stem:
                assert axes[-1]==4 and all(t in texts for t in ("80 / 100 / 120%","80 / 100%","80 / 120%","100 / 120%"))
                assert sum(t.startswith("n = ") for t in texts)==4
                fixed+=1
            if stem.startswith("03_paired_savings_"):
                cells.append(texts.count("无共同可靠流" if lang=="zh" else "No common"))
                assert all(t in texts for t in ("80/100%","80/120%","100/120%"))
                pair_pages+=1
            if stem.startswith("07_"):
                parts=stem.split("_");case=parts[2]
                if parts[1]=="thermal":
                    absent=sum(not plans[level,case,a] for level in LEVELS for a in dict(GROUPS)[parts[3]])
                else:absent=2*sum(not plans[level,case,parts[3]] for level in LEVELS)
                assert texts.count("未获得安全排程" if lang=="zh" else "No safe schedule")==absent,(lang,stem,absent)
                missing+=absent
        assert axes[0]==axes[1]>0 and (not cells or cells[0]==cells[1]),stem
        count+=1
    path=OUT/"figures/verification.json";record=json.loads(path.read_bytes())
    record["semantic_checks"]=dict(equal_axis_counts=count,fixed_load_pages=fixed,two_load_pair_pages=pair_pages,
                                   matched_no_safe_labels_across_languages=missing,
                                   python_cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-start)
    path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    audit.OUT=OUT;audit.expected=expected;audit.proof_sheet=load_proofs
    audit.main()
    semantic_parity()

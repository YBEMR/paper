"""Independently render both language editions and check figure coverage and semantics."""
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
from ablation_figure_data import ARMS,COMPARISONS,FLOWS,GROUPS,OUT,TYPICAL

original_sheet=audit.proof_sheet


def expected():
    names={"03_safety_coverage","04_first_safe_time","04_stage_overhead","05_common_start_thermal_objective",
           "07_nomination_and_recovery","07_map_contrasts_and_opportunity"}
    names.update("04_incumbent_"+c for c in FLOWS)
    for group,arms in GROUPS:
        names.update(["02_mechanism_gains_"+group,"04_coverage_time_"+group])
        for i in (0,6):names.add(f"01_system_energy_{group}_{FLOWS[i]}_{FLOWS[i+5]}")
        for c in TYPICAL:
            names.add("06_energy_components_"+c)
            for kind in ("window_candidates","retained_thermal_state","window_decisions","certified_temperature","frequency"):
                names.add(f"06_{kind}_{c}_{group}")
    for a in ("Full","No-Thermal-DVFS"):
        for i in (0,6):names.add(f"05_stage_{a}_{FLOWS[i]}_{FLOWS[i+5]}")
    return names


def proof_sheet(proofs,dest,lang):
    original_sheet(proofs,dest,lang+("_svg_color" if lang=="zh" else "_svg_gray"))
    complementary=[]
    for stem,_ in proofs:
        with Image.open(OUT/"figures"/lang/(stem+".png")) as im:
            im.thumbnail((580,580),Image.Resampling.LANCZOS)
            complementary.append((stem,im.convert("L" if lang=="zh" else "RGB")))
    original_sheet(complementary,dest,lang+("_png_gray" if lang=="zh" else "_png_color"))


def semantic_parity():
    cpu=time.process_time();start=time.perf_counter()
    ns="{http://www.w3.org/2000/svg}";count=0;gain_labels=0
    for stem in sorted(expected()):
        axes=[]
        for lang in ("zh","en"):
            doc=ET.parse(OUT/"figures"/lang/(stem+".svg")).getroot()
            axes.append(sum(bool(re.fullmatch(r"axes_\d+",g.get("id",""))) for g in doc.iter(ns+"g")))
            if stem.startswith("02_mechanism_gains_"):
                group=stem.rsplit("_",1)[1]
                labels=["".join(t.itertext()) for t in doc.iter(ns+"text")]
                for keep,remove in dict(COMPARISONS)[group]:
                    assert any(keep in s and remove in s for s in labels),(lang,stem,keep,remove)
                    gain_labels+=1
        assert axes[0]==axes[1]>0,stem
        count+=1
    path=OUT/"figures/verification.json";v=json.loads(path.read_bytes())
    v["semantic_checks"]=dict(equal_axis_counts=count,matching_contrast_titles=gain_labels,
        cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-start)
    path.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    audit.OUT=OUT;audit.expected=expected;audit.proof_sheet=proof_sheet
    audit.main();semantic_parity()

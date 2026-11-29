"""Independently render every SVG, verify the release inputs and compare bilingual proofs."""
import csv
import sys
from pathlib import Path
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import verify_figures as audit
from formal_data import ARMS, CASES
from figure_mix_data import OUT,TYPICAL

base_sheet=audit.proof_sheet


def expected():
    flows=[o["id"] for o in CASES]
    names={"10_delivery_timing","10_anytime_outcomes",*(f"02_paired_savings_{a}" for a in ARMS[1:])}
    for group in ("main","aux"):
        names.update([f"03_coverage_{group}",f"07_peak_safe_{group}",f"07_peak_failed_{group}",f"10_anytime_coverage_{group}"])
        for prefix in ("01_system_energy","01_per_request_energy"):
            names.add(prefix+"_fixed_"+group)
            for i in range(0,len(flows),4):names.add(f"{prefix}_{group}_{flows[i]}_{flows[i+3]}")
        for c in TYPICAL:
            names.update([f"08_components_total_{c}",f"08_components_per_request_{c}",
                          f"09_thermal_{c}_{group}",f"10_anytime_{c}_{group}"])
    with (OUT/"tables/representatives.csv").open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if r["case"] in TYPICAL and r["plan"]:
                names.update(f"09_schedule_{r['case']}_{r['arm']}_{view}" for view in ("full","detail"))
    names.update({"04_allocation_fixed","05_device_load_fixed","06_frequency_fixed"})
    names.update(f"{stem}_{c}" for stem in ("04_allocation","05_device_load","06_frequency") for c in flows)
    return names


def load_proofs(proofs,dest,lang):
    base_sheet(proofs,dest,lang+("_svg_color" if lang=="zh" else "_svg_gray"))
    other=[]
    for stem,_ in proofs:
        with Image.open(OUT/"figures"/lang/(stem+".png")) as image:
            image.thumbnail((580,580),Image.Resampling.LANCZOS)
            other.append((stem,image.convert("L" if lang=="zh" else "RGB")))
    base_sheet(other,dest,lang+("_png_gray" if lang=="zh" else "_png_color"))


if __name__=="__main__":
    audit.OUT=OUT;audit.expected=expected;audit.proof_sheet=load_proofs
    audit.main()

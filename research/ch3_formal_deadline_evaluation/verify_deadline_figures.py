"""Independently render every SVG, verify the release inputs and compare bilingual proofs."""
import csv
import sys
from pathlib import Path
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import verify_figures as audit
from formal_data import ARMS, CASES
from figure_deadline_data import OUT,TYPICAL,record_resources

base_sheet=audit.proof_sheet


def expected():
    flows=[o["id"] for o in CASES]
    names={"09_anytime_outcomes",*(f"02_paired_savings_{a}" for a in ARMS[1:])}
    for group in ("main","aux"):
        names.update(f"{prefix}_{group}" for prefix in ("03_coverage","06_peak_safe","06_peak_failed","09_anytime_coverage","01_system_energy_fixed"))
        for i in range(0,len(flows),4):
            names.add(f"01_system_energy_{group}_{flows[i]}_{flows[i+3]}")
        for cohort in ("available","fixed"):
            names.add(f"05_response_{cohort}_{group}")
            names.update(f"04_frequency_{domain}_{cohort}_{group}" for domain in ("cpu","gpu","npu"))
        for c in TYPICAL:
            names.update([f"07_components_{c}",f"08_thermal_{c}_{group}",f"09_anytime_{c}_{group}"])
    with (OUT/"tables/representatives.csv").open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if r["case"] in TYPICAL and r["plan"]:
                names.update(f"08_schedule_{r['case']}_{r['arm']}_{view}" for view in ("full","detail"))
    return names


def deadline_proofs(proofs,dest,lang):
    base_sheet(proofs,dest,lang+("_svg_color" if lang=="zh" else "_svg_gray"))
    other=[]
    for stem,_ in proofs:
        with Image.open(OUT/"figures"/lang/(stem+".png")) as image:
            image.thumbnail((580,580),Image.Resampling.LANCZOS)
            other.append((stem,image.convert("L" if lang=="zh" else "RGB")))
    base_sheet(other,dest,lang+("_png_gray" if lang=="zh" else "_png_color"))


def main():
    png_dir = OUT / "figures"
    for lang in ("zh", "en"):
        for path in (png_dir / lang).glob("*.png"):
            with Image.open(path) as image:
                assert all(abs(dpi-320)<.1 for dpi in image.info["dpi"]), path
                assert abs(image.width*25.4/320-155)<.1, path
    audit.OUT=OUT;audit.expected=expected;audit.proof_sheet=deadline_proofs
    audit.main()


if __name__=="__main__":
    record_resources("verify", main)

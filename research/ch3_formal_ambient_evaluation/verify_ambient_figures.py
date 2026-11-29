"""Use the previous release's independent SVG renderer and bilingual bitmap checks."""
import sys
from pathlib import Path
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import verify_figures as audit
from formal_data import ARMS, CASES

base_sheet=audit.proof_sheet

def ambient_proofs(proofs,dest,lang):
    """Check both print modes per language using the two deliverable formats."""
    base_sheet(proofs,dest,lang+("_svg_color" if lang=="zh" else "_svg_gray"))
    complementary=[]
    for stem,_ in proofs:
        with Image.open(HERE/"results/figures"/lang/(stem+".png")) as bitmap:
            bitmap.thumbnail((580,580),Image.Resampling.LANCZOS)
            complementary.append((stem,bitmap.convert("L" if lang=="zh" else "RGB")))
    base_sheet(complementary,dest,lang+("_png_gray" if lang=="zh" else "_png_color"))

def expected():
    flows=[r["id"] for r in CASES]
    stems={f"03_paired_saving_{a}" for a in ARMS[1:]}
    stems.add("07_anytime_outcomes")
    for group in ("main","aux"):
        stems.update([f"01_coverage_{group}",f"02_fixed_energy_{group}",f"04_peak_failed_{group}",
                      f"04_peak_safe_{group}",f"07_anytime_coverage_{group}"])
        for i in range(0,12,4):
            stems.add(f"02_energy_{group}_{flows[i]}_{flows[i+3]}")
        for c in ("N02","N09","N12"):
            stems.update([f"05_thermal_{c}_{group}",f"06_components_{c}",f"07_anytime_{c}_{group}"])
    return stems

if __name__=="__main__":
    audit.OUT=HERE/"results"
    audit.expected=expected
    audit.proof_sheet=ambient_proofs
    audit.main()

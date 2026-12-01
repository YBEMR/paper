"""Independently render the six groups of vector figures and compare the PNGs."""
import importlib.util
from hashlib import sha256
from pathlib import Path

from plot import OUT, NAMES
from formal_data import dump

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "figure_renderer", HERE.parent/"ch3_formal_energy_evaluation/verify_figures.py")
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


if __name__=="__main__":
    root = OUT/"figures"
    stems = {f"{n:02d}_{s}" for n,s in enumerate(NAMES,1)}
    files = [dict(file=p.relative_to(OUT).as_posix(),sha256=sha256(p.read_bytes()).hexdigest())
             for p in sorted(root.glob("*/*")) if p.suffix in (".png",".svg")]
    inputs = {f"tables/{s}.csv":sha256((OUT/f"tables/{s}.csv").read_bytes()).hexdigest()
              for s in ("arm_summary","paired_work","quality_rates","target_pairs","target_summary",
                        "energy_pairs","energy_summary","fixed_cohorts","early_behavior","early_summary","steps","cells")}
    dump(root/"manifest.json",dict(files=files,source_sha256=inputs))
    VERIFY.OUT = OUT
    VERIFY.expected = lambda: stems
    VERIFY.main()
    for path in (root/"manifest.json",root/"verification.json"):
        path.write_bytes(path.read_bytes().replace(b"\r\n",b"\n"))

"""Independently render every SVG and verify the bilingual export."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import verify_figures as audit
from plot_parameters import FILES

if __name__=="__main__":
    audit.OUT=HERE/"results"
    audit.expected=lambda:set(FILES)|{"03_beam_expansion","05_map_positions","04_thermal_system_energy"}
    audit.main()

"""Editable booktabs table of paired savings and delivery denominators."""
import csv
from pathlib import Path

HERE=Path(__file__).resolve().parent
rows={(r["panel"],r["arm"]):r for r in csv.DictReader((HERE/"baseline_summary.csv").open())}
lines=[r"\begin{tabular}{lrrr}",r"\toprule",
       r" & \multicolumn{3}{c}{平均节能率（\%）与配对数/登记数} \\",
       r"\cmidrule(lr){2-4}",
       r"对照方法 & 两类主组 & 四类主组 & 多场景组 \\",
       r"\midrule"]
for arm in ["Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint"]:
    vals=[]
    for panel in ["primary","central","multiscene"]:
        r=rows[panel,arm]
        vals.append(f"{float(r['mean_saving_pct']):.3f} ({r['paired']}/{r['registered']})")
    lines.append(" & ".join([arm,*vals])+r" \\")
lines.extend([r"\bottomrule",r"\end{tabular}"])
(HERE/"performance.tex").write_text("\n".join(lines)+"\n",encoding="utf8",newline="\n")

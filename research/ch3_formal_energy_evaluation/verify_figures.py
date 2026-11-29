"""Check bilingual panel inventory, hashes, PDF text/fonts and PDF/PNG render agreement."""
import argparse
import re
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from formal_data import CASES, OUT, digest, dump, read, read_json


def expected():
    names={"01_system_energy_main","01_system_energy_aux","02_paired_energy_saving","03_safe_schedule_coverage",
           "04_energy_by_duration_main","04_energy_by_duration_aux","05_saving_by_load_main","05_saving_by_load_aux",
           "06_coverage_over_time","08_physical_energy_components"}
    for obj in CASES: names.add("06_incumbents_"+obj["id"])
    for r in read("representatives"):
        c,a=r["case"],r["arm"]
        if c not in ("N02","N09","N12"):continue
        names.add("07_node_temperatures_"+c)
        if a not in ("Proposed","C2"):continue
        base=f"09_execution_frequency_{c}_{a}"
        if r["plan"]:
            names.update((base+"_full",base+"_detail"))
        elif a=="Proposed": names.add(base)
    return names


def proof_sheet(proofs,dest,lang):
    dest.mkdir(parents=True,exist_ok=True)
    for k in range(0,len(proofs),6):
        cols=2;thumb=(435,445);label=24
        image=Image.new("RGB",(cols*thumb[0],3*(thumb[1]+label)), "white")
        draw=ImageDraw.Draw(image)
        for index,(stem,preview) in enumerate(proofs[k:k+6]):
            img=preview.copy().convert("RGB")
            img.thumbnail((thumb[0]-8,thumb[1]-6))
            col=index%cols;row=index//cols
            xx=col*thumb[0]+(thumb[0]-img.width)//2;yy=row*(thumb[1]+label)
            draw.text((col*thumb[0]+5,yy+1),stem,fill="black")
            image.paste(img,(xx,yy+label))
        image.save(dest/f"{lang}_{k//6+1:02}.png")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--proofs",type=Path,help="Optional directory for rendered proof sheets outside release.")
    opt=cli.parse_args()
    tic,cpu=time.perf_counter(),time.process_time()
    fig=OUT/"figures"; manifest=read_json(fig/"manifest.json")
    files={r["file"]:r for r in manifest["files"]}
    stems=expected();checks=[]
    assert len(files)==len(manifest["files"])==4*len(stems)
    with tempfile.TemporaryDirectory() as tmp:
        prefix=str(Path(tmp)/"preview")
        for lang in ("zh","en"):
            proves=[]
            for fmt in ("pdf","png"):
                assert {p.stem for p in (fig/lang).glob("*."+fmt)}==stems
            for stem in sorted(stems):
                pdf=fig/lang/(stem+".pdf");png=pdf.with_suffix(".png")
                for path in (pdf,png):
                    assert digest(path.read_bytes())==files[path.relative_to(OUT).as_posix()]["sha256"]
                text=subprocess.check_output(["pdftotext","-enc","UTF-8",str(pdf),"-"]).decode("utf8")
                assert text.strip() and "�" not in text and "□" not in text, (lang,stem)
                if lang=="zh": assert re.search(r"[\u4e00-\u9fff]",text),(lang,stem,text)
                fontlines=subprocess.check_output(["pdffonts",str(pdf)]).decode("utf8",errors="replace").splitlines()[2:]
                assert fontlines and all(re.search(r"\byes\s+yes\s+yes\b",line) for line in fontlines), (lang,stem,fontlines)
                subprocess.run(["pdftoppm","-r","96","-png","-singlefile",str(pdf),prefix],check=True)
                with Image.open(prefix+".png") as ref,Image.open(png) as preview:
                    assert min(preview.info["dpi"])>=300
                    size=ref.size
                    source=np.asarray(preview.convert("L").resize(size,Image.Resampling.LANCZOS),dtype=float)
                    target=np.asarray(ref.convert("L"),dtype=float)
                    error=float(np.mean(abs(source-target)))
                    # Different PDF and PNG rasterizers have different font and line hinting.
                    assert error<23 and np.mean(target<210)>.002, (lang,stem,error)
                    if opt.proofs:
                        proves.append((stem,ref.copy().convert("L") if lang=="en" else ref.copy()))
                checks.append(dict(lang=lang,name=stem,pdf_png_grayscale_mean_difference_0_to_255=round(error,3)))
            if opt.proofs:proof_sheet(proves,opt.proofs,lang)
    dump(fig/"verification.json",dict(passed=True,rendered_pdfs=len(checks),checked_pngs=len(checks),
         complete_bilingual_sets=len(stems),qa_cpu_s=time.process_time()-cpu,qa_wall_s=time.perf_counter()-tic,
         checks=checks))
    print("Verified",len(checks),"PDF/PNG pairs;",len(stems),"panels per language")


if __name__=="__main__":
    main()

"""Check bilingual panels, hashes, SVG text/vectors and independent SVG/PNG render agreement."""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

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


def render_svg(pairs):
    """Render every vector at 96 dpi with librsvg (CLI or Node sharp)."""
    exe=shutil.which("rsvg-convert")
    if exe:
        for vector,png in pairs:
            subprocess.run([exe,"--dpi-x=96","--dpi-y=96","--background-color=white","-o",png,vector],check=True)
        return "rsvg-convert",None
    driver="""
    const fs=require("fs"), sharp=require("sharp");
    (async()=>{
      for (const [source,out] of JSON.parse(fs.readFileSync(0,"utf8"))) {
        await sharp(source,{density:96}).flatten({background:"#fff"}).png().toFile(out);
      }
      const cpu=process.cpuUsage();
      console.log(JSON.stringify({renderer:"librsvg "+sharp.versions.rsvg+" / sharp "+sharp.versions.sharp,
                                  cpu_s:(cpu.user+cpu.system)/1e6}));
    })().catch(e=>{console.error(e);process.exitCode=1});
    """
    got=subprocess.run([os.environ.get("NODE_BINARY","node"),"-e",driver],input=json.dumps(pairs),
                       text=True,check=True,capture_output=True)
    result=json.loads(got.stdout)
    return result["renderer"],result["cpu_s"]


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--proofs",type=Path,help="Optional directory for rendered proof sheets outside release.")
    opt=cli.parse_args()
    tic,cpu=time.perf_counter(),time.process_time()
    fig=OUT/"figures"; manifest=read_json(fig/"manifest.json")
    files={r["file"]:r for r in manifest["files"]}
    for source,h in manifest["source_sha256"].items():
        assert digest((OUT/source).read_bytes())==h
    stems=expected();checks=[]
    assert len(files)==len(manifest["files"])==4*len(stems)
    with tempfile.TemporaryDirectory() as tmp:
        pairs=[(str(fig/lang/(stem+".svg")),str(Path(tmp)/(lang+"-"+stem+".png")))
               for lang in ("zh","en") for stem in sorted(stems)]
        renderer,renderer_cpu=render_svg(pairs)
        for lang in ("zh","en"):
            proves=[]
            for fmt in ("svg","png"):
                assert {p.stem for p in (fig/lang).glob("*."+fmt)}==stems
            for stem in sorted(stems):
                svg=fig/lang/(stem+".svg");png=svg.with_suffix(".png")
                for path in (svg,png):
                    assert digest(path.read_bytes())==files[path.relative_to(OUT).as_posix()]["sha256"]
                root=ET.parse(svg).getroot()
                ns="{http://www.w3.org/2000/svg}"
                texts=list(root.iter(ns+"text"))
                text=" ".join("".join(el.itertext()) for el in texts)
                assert text.strip() and "�" not in text and "□" not in text, (lang,stem)
                assert not list(root.iter(ns+"image")) and list(root.iter(ns+"path"))
                if lang=="zh": assert re.search(r"[\u4e00-\u9fff]",text),(lang,stem,text)
                with Image.open(Path(tmp)/(lang+"-"+stem+".png")) as ref,Image.open(png) as preview:
                    assert min(preview.info["dpi"])>=300
                    size=ref.size
                    source=np.asarray(preview.convert("L").resize(size,Image.Resampling.LANCZOS),dtype=float)
                    target=np.asarray(ref.convert("L"),dtype=float)
                    error=float(np.mean(abs(source-target)))
                    # Different SVG and PNG rasterizers have different font and line hinting.
                    assert error<23 and np.mean(target<210)>.002, (lang,stem,error)
                    if opt.proofs:
                        proves.append((stem,ref.copy().convert("L") if lang=="en" else ref.copy()))
                checks.append(dict(lang=lang,name=stem,svg_png_grayscale_mean_difference_0_to_255=round(error,3)))
            if opt.proofs:proof_sheet(proves,opt.proofs,lang)
    dump(fig/"verification.json",dict(passed=True,renderer=renderer,renderer_child_cpu_s=renderer_cpu,
         rendered_svgs=len(checks),checked_pngs=len(checks),
         complete_bilingual_sets=len(stems),qa_python_cpu_s=time.process_time()-cpu,qa_wall_s=time.perf_counter()-tic,
         checks=checks))
    print("Verified",len(checks),"SVG/PNG pairs;",len(stems),"panels per language")


if __name__=="__main__":
    main()

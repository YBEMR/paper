"""Build a clean, paginated reading copy without touching the annotated original."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "thesis"
OUT = ROOT / "cloud-output"
RUN = os.environ.get("GITHUB_SHA") or subprocess.check_output(
    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
SOURCE = subprocess.check_output(["git", "rev-parse", RUN + ":thesis"], cwd=ROOT, text=True).strip()

def write(path, text):
    path.write_bytes(text.encode("utf-8"))

def portable_fonts(d):
    # Only patch the scratch copy. The manuscript keeps its original font settings.
    main = d / "main.tex"
    source = main.read_text(encoding="utf-8")
    source, n = re.subn(r"(\\documentclass\[)([^]]+)(\]\{ctexbook\})",
                        r"\1fontset=fandol,\2\3", source, count=1)
    if n != 1 or source.count("fontset=") != 1:
        raise RuntimeError("Check ctexbook fontset before changing the preview profile")
    write(main, source)
    cfg = d / "latex_settings/custom-chinese.tex"
    settings = cfg.read_text(encoding="utf-8")
    def family(m):
        return m.group(1) + ("{texgyretermes}[\n"
            "    Extension = .otf,\n    UprightFont = *-regular,\n"
            "    BoldFont = *-bold,\n    ItalicFont = *-italic,\n"
            "    BoldItalicFont = *-bolditalic\n]")
    settings, n = re.subn(r"(\\set(?:main|sans|mono)font)\{Times New Roman\}\[[^\]]*\]",
                           family, settings)
    if n != 3:
        raise RuntimeError("Check the Latin font configuration for the preview profile")
    write(cfg, settings)

def compile_tex(d):
    for i in range(1,5):
        print(f"XeLaTeX pass {i}", flush=True)
        proc = subprocess.run(["xelatex", "-no-shell-escape", "-halt-on-error",
                              "-file-line-error", "-interaction=nonstopmode", "main.tex"],
                              cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        if proc.returncode:
            print(proc.stdout.decode("utf-8", errors="replace")[-3200:])
            raise SystemExit(proc.returncode)
        log = (d / "main.log").read_text(encoding="utf-8", errors="replace")
        issues = re.findall(r"^.*(?:undefined references|undefined citations|Citation .*undefined|"
                            r"Reference .*undefined|Rerun to get|Label.s. may have changed|"
                            r"multiply defined|Missing character:).*$", log, flags=re.M|re.I)
        if i >= 3 and not issues:
            return log
    raise RuntimeError("Check the final pass\n" + "\n".join(issues[:25]))

def pages(pdf):
    data = subprocess.check_output(["pdftotext","-enc","UTF-8","-layout","-","-"],
                                   input=pdf.read_bytes())
    return data.decode("utf-8").replace("\r","").rstrip("\f").split("\f")

def check_algorithm_names(pages):
    # The glossary alone must not satisfy the Chapter 3 inclusion check.
    compact = [re.sub(r"\s+", "", page) for page in pages]
    if len(compact) < 2 or not any(re.search(r"(?<!-)QLDP算法参数", p) for p in compact):
        raise RuntimeError("Missing QLDP parameter table. Check Chapter 3 inclusion.")
    if not any("缩略词表" in p and "F-QLDP" in p for p in compact):
        raise RuntimeError("Missing F-QLDP in the list of abbreviations.")
    if any("MixedPrefix" in p for p in compact):
        raise RuntimeError("Old algorithm name still present in the compiled thesis.")

def build():
    with tempfile.TemporaryDirectory(prefix="thesis-") as tmp:
        d = Path(tmp)/"copy"
        shutil.copytree(SRC, d, ignore=shutil.ignore_patterns(
            "main.pdf", "reading", "build", "*.aux", "*.log", "*.toc", "*.out"))
        portable_fonts(d)
        log = compile_tex(d)
        pdf = d/"main.pdf"
        new = pages(pdf)
        baseline = pages(SRC/"main.pdf")
        check_algorithm_names(new)
        OUT.mkdir(exist_ok=False)
        shutil.copyfile(pdf, OUT/"main.pdf")
        for i in range(0,len(new),10):
            page_text = "\n\n".join(f"===== PDF 第 {j+1} 页 =====\n\n{new[j].strip()}"
                                     for j in range(i,min(i+10,len(new))))
            write(OUT/f"p{i+1:03}-{min(i+10,len(new)):03}.txt", page_text+"\n")
        widths = [float(n) for n in re.findall(r"Overfull \\hbox \(([0-9.]+)pt too wide", log)]
        info = {"source_commit": RUN, "thesis_tree": SOURCE,
                "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                "pages": len(new), "annotated_reference_pages":len(baseline),
                "fonts": "Fandol + TeX Gyre Termes", "overfull_hboxes_pt": widths,
                "engine":subprocess.check_output(["xelatex","--version"]).decode().splitlines()[0]}
        print(json.dumps(info), flush=True)
        write(OUT/"build.json", json.dumps(info,ensure_ascii=False,indent=2)+"\n")
        base = "https://github.com/YBEMR/paper"
        write(OUT/"README.md", f"""# 硕士论文 · 云端编译稿

[阅读最新编译稿](main.pdf) · [对应源码]({base}/tree/{RUN}/thesis) · [编译记录](build.json)

共 {len(new)} 页，采用 Fandol 和 TeX Gyre Termes 字体。与原排版的字体、行距及分页可能略有差异。按 PDF 页序提取的正文见本目录 p 开头的文本文件。

[原审阅稿]({base}/blob/{RUN}/thesis/main.pdf)及其[批注索引]({base}/blob/{RUN}/thesis/reading/annotations.md)保留在源码分支中。批注位置以原审阅稿为准。
""")

if __name__ == "__main__":
    build()

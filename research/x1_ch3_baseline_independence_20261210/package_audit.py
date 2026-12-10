"""Package the audit files and immutable subset for a self-contained replay."""
import argparse
import json
from zipfile import ZIP_DEFLATED, ZipFile

from run_audit import HERE, META
from summarize import read_receipts


def pack(allow_partial):
    count = len(read_receipts("formal", META["revision"]))
    if count != 176 and not allow_partial:
        raise RuntimeError(f"Formal receipts {count}/176")
    output = HERE.parent / ("X1_ch3_baseline_audit.zip" if count == 176 else "X1_ch3_baseline_audit_in_progress.zip")
    files = [HERE / name for name in (
        "专项复核报告.md", "机制审计表.md", "report_template.md", "protocol.json", "runtime_files.json",
        "independent.py", "run_audit.py", "prepare_runtime.py", "verify_audit.py", "verify_receipts.py", "verify_frozen_receipts.py",
        "summarize.py", "plot_audit.py", "publish_audit.py", "package_audit.py", "parallel_formal.py",
    )]
    for directory in ("tables", "figures", "pilot_v1", "pilot_v2", "results", "results_v2", "results_v3", "results_v3_parallel"):
        files.extend(path for path in (HERE / directory).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".tmp")
    pdf_dir = HERE.parent / "latex" / "figures" / HERE.name
    pdfs = sorted(pdf_dir.glob("*.pdf")) if pdf_dir.is_dir() else []
    runtime = json.loads((HERE / "runtime_files.json").read_bytes())
    files.extend(HERE / "runtime" / name for name in runtime["files"])
    temporary = output.with_suffix(".tmp")
    with ZipFile(temporary, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for file in sorted(files):
            name = file.relative_to(HERE).as_posix()
            if name in ("专项复核报告.md", "report_template.md"):
                document = file.read_text(encoding="utf-8").replace(
                    f"../latex/figures/{HERE.name}/", "figures/"
                ).replace(
                    "prepare_runtime.py --repository ../..", "prepare_runtime.py"
                ).replace(
                    "verify_frozen_receipts.py --repository ../..",
                    "verify_frozen_receipts.py --repository '<冻结仓库路径>'"
                )
                archive.writestr(name, document)
            elif not (file.suffix == ".pdf" and pdfs):
                archive.write(file, name)
        for file in pdfs:
            archive.write(file, "figures/" + file.name)
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise IOError("ZIP CRC check failed")
    temporary.replace(output)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-partial", action="store_true")
    pack(parser.parse_args().allow_partial)

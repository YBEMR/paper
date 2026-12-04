"""Verify the frozen payload, formal row identities, numerical gates and figures."""

import argparse
from collections import Counter
import csv
import gzip
import hashlib
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image

from replay_pool import HERE, read_csv, read_json


RELEASE = HERE/"results/resume"
TOP = ("RESUME_PROTOCOL.md","RESUME_REPORT_zh.md","APPENDIX_RESUME_zh.md","launch_native.json",
       "launch_extended.json","results/native_dp_pairs.csv","results/native_dp_request_frequencies.csv.gz",
       "results/native_dp_receipt.json","results/extended_clock_domain.json",
       "results/extended_clock_witnesses.csv","results/resume_admission.json",
       "restore_runtime.py","formal_resume.py","trial_metrics.py","taylor_clock.py","verify_clock.py",
       "ingest_resume.py","analyze_resume.py","resume_appendix.py","plot_resume.py","seal_resume.py",
       "verify_resume.py","pair_dp.py")


def h(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main(audit):
    rows = read_csv(RELEASE/"formal_cells.csv")
    keys = ("model","case","method","repeat")
    frozen = read_csv(HERE/"results/formal_matrix.csv")
    planned = [tuple(row[k] for k in keys) for row in frozen if row["execution"]=="unissued"]
    assert len(planned)==len(rows)==312 and set(planned)=={tuple(row[k] for k in keys) for row in rows}
    assert Counter(row["run_id"] for row in rows)=={"47331522577":216,"47332604391":96}
    assert not any(row["stop"]=="fault" for row in rows)
    account = read_json(RELEASE/"observation_budget.json")
    assert account["new_traces_replayed"]==0 and account["previous_formal_reused"]==36
    assert account["new_not_observed"]==0 and account["nominal_seconds_for_observed_new"]==18720
    for arm,expected in (("Full",3),("Load-risk",0)):
        actual = [r for r in rows if r["model"]=="C050" and r["case"]=="N12" and r["method"]==arm]
        assert sum(int(r["safe"]) for r in actual)==expected
        assert sum(int(r["unique_new_search_safe"])>0 for r in actual)==expected
    pairs = read_csv(HERE/"results/native_dp_pairs.csv")
    dp = read_json(HERE/"results/native_dp_receipt.json")
    assert len(pairs)==16 and dp["validation"]["kernel_fixtures"]==12
    assert h(HERE/"results/native_dp_pairs.csv")==dp["paired_dp_sha256"]
    raw = gzip.decompress((HERE/"results/native_dp_request_frequencies.csv.gz").read_bytes())
    assert hashlib.sha256(raw).hexdigest()==dp["request_frequencies_uncompressed_sha256"]
    frequencies = Counter()
    for r in csv.DictReader(raw.decode().splitlines()):
        frequencies[r["model"],r["case"]] += r["reference_OPP"]!=r["thermal_OPP"]
    assert all(frequencies[r["model"],r["case"]]==int(r["different_frequency_requests"]) for r in pairs)
    strict = read_json(HERE/"results/extended_clock_domain.json")
    assert strict["certificates_checked"]==16 and strict["old_pool_replays"]==0
    assert max(row["full_horizon_energy_error_upper_J"] for row in strict["models"].values())<1e-6
    figures = tuple((RELEASE/"figures").iterdir())
    assert len(figures)==8
    for file in figures:
        if file.suffix==".png":
            with Image.open(file) as img:
                assert abs(img.info["dpi"][0]-320)<1
                img.verify()
        else:
            assert ElementTree.parse(file).getroot().tag.endswith("}svg")
    payload = sorted([*(HERE/p for p in TOP),*(p for p in RELEASE.rglob("*") if p.is_file())])
    expected = "".join(h(p)+"  "+p.relative_to(HERE).as_posix()+"\n" for p in payload)
    sums = HERE/"RESUME_SHA256SUMS"
    if sums.is_file():
        assert sums.read_text()==expected
    else:
        sums.write_text(expected,encoding="utf-8",newline="\n")
    if audit:
        manifest = read_json(audit/"manifest.json")
        assert manifest["formal_cells"]==312
        for row in manifest["archives"]:
            assert h(audit/row["name"])==row["sha256"]
    print(f"Verified {len(payload)} files, 312 new trials, 16 DP pairs and 16 extended witnesses.")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--audit",type=Path)
    main(cli.parse_args().audit)

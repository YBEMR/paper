"""Generate the immutable 540-cell register and the input file digests."""

from electrical import HERE, NORMALIZED, REF_DP, SOURCES, THERMAL, variants
from formal_resume import hashfile
from replay_pool import read_json, write_csv, write_json


def main():
    flows = read_json(THERMAL/"registration.json")["flows"]
    precheck = HERE/"results/precheck"
    specs = read_json(precheck/"physical.json")
    rows = []
    for model in variants():
        if model=="Base":
            continue
        for group in (("fixed","normalized") if model in NORMALIZED else ("fixed",)):
            items = flows if group=="fixed" else [row for row in flows if row["id"]=="N09"]
            methods = ["Full","Load-risk"] + (["Ref-DP"] if group=="fixed" and model in REF_DP else [])
            for flow in items:
                for repeat in (1,2,3):
                    for method in methods:
                        rows.append(dict(model=model,group=group,case=flow["id"],method=method,
                                         repeat=repeat,budget_s=60,
                                         precheck="admissible" if specs[model]["original_certificate_domain_pass"]
                                         else "held_physical_or_numerical"))
    assert len(rows)==540
    write_csv(HERE/"matrix.csv",rows)
    write_json(HERE/"precheck_sha256.json",{path.name:hashfile(path) for path in sorted(precheck.iterdir())})
    write_json(HERE/"registration.json",dict(sources=SOURCES,flows=flows,ambient_C=35,limit_C=80,
        relative_deadline_ms=300,variants=specs.keys() and list(specs),
        same_mapping_pairs=list(REF_DP), normalized=list(NORMALIZED),
        historical_base_cells=36,new_max_cells=540,nominal_seconds=32400,
        admission="Frozen Linux supervisor and DP, original native Taylor guard, physical/profile regeneration and exact integer bounds",
        reproducible_budget="Three registered repetitions; Full and Load-risk in all electrical models, Ref-DP in four; capacity-normalized results independent",
        reliable_safe_minimum_repetitions=2, section_A_archive_size=1321,
        precheck_sha256=hashfile(precheck/"physical.json"),
        matrix_sha256=hashfile(HERE/"matrix.csv"),
        profiles_sha256=hashfile(HERE/"precheck_sha256.json")))


if __name__=="__main__":
    main()

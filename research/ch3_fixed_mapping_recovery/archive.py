"""Freeze timing-feasible HOT nominations and restore run-specific evidence."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile
from time import perf_counter
import zlib

import numpy as np

HERE = Path(__file__).resolve().parent
FORMAL = "a38630d8b9e2a025e13992203e64b760b8e33870"
SOURCES = {
    "deadline": ("92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea", "deadline_ms", 200, "D200", ("N10",)),
    "ambient": ("b376f175b3eee9021ba70b28ee60bd167b09e767", "ambient", 45, "T45", ("N01", "N04", "N05")),
    "task_mix": ("c9bbaf8c50306e01bd648610bdc446bd639d111b", "mix_pct", 70, "A70", ("N11", "N12")),
}
RESTORE = "423c9417f3085be7e7f9f78280f3bc52690efaa2"


def sha(body):
    return hashlib.sha256(body).hexdigest()


def sha_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")
    tmp.replace(path)


def table(path):
    with path.open(encoding="utf8", newline="") as file:
        return list(csv.DictReader(file))


def mapping(plan):
    return bytes(row[0] for row in plan["rows"])


class Archive:
    def __init__(self, root, parts):
        self.root = root
        self.index = read(root / "index.json")
        self.tars = {p: tarfile.open(root / p) for p in parts}
        self.maps = {}

    def close(self):
        for pack in self.tars.values():
            pack.close()

    def member(self, part, name):
        return zlib.decompress(self.tars[part].extractfile(name).read())

    def map_for(self, key):
        if key not in self.maps:
            p = self.index["plans"][key]
            plan = self.member(p["archive"], key + "/plan")
            assert sha(plan.strip()) == key and sha(plan) == p["plan_sha"]
            self.maps[key] = sha(mapping(json.loads(plan)))
        return self.maps[key]


def restore(archive, restore_fn, row, dest, case):
    key, cert_key = row["plan"], row["certificate_sha256"]
    restore_fn(archive.root, key, dest)
    idx = archive.index
    p = idx["plans"][key]
    exact_cert = archive.member(*idx["certificates"][cert_key])
    assert sha(exact_cert) == cert_key
    (dest / "certificate.json").write_bytes(exact_cert)
    cert = json.loads(exact_cert)
    meta = cert["metrics"]
    assert cert["plan_sha256"] == key
    for field, expected in {"J": meta["E_J"], "lo": meta["E_bounds"][0],
                            "hi": meta["E_bounds"][1], "peak_C": max(meta["peak_hi"]),
                            "slack_ms": meta["min_deadline_slack_ms"],
                            **dict(zip(("peak_cpu1_C", "peak_cpu2_C", "peak_gpu_C", "peak_npu_C"), meta["peak_hi"]))}.items():
        assert abs(float(row[field]) - expected) < 1e-10, (field, row[field], expected)
    assert min(meta["minimum_lo"]) >= 20 and max(meta["peak_hi"]) <= 100
    assert meta["min_deadline_slack_ms"] >= 0 and meta["status"] == row.get("status", "SAFE")
    assert abs(meta["external_J"] - 0.3 * case["horizon_ticks"] / 10000) < 1e-12
    trace = np.load(dest / "trace.npz", allow_pickle=False)["events"]
    assert trace.dtype == np.float64 and np.isfinite(trace).all() and trace.shape[1] == 31
    assert trace[0, 0] == 0 and trace[-1, 1] == case["horizon_ticks"]
    assert np.array_equal(trace[1:, 0], trace[:-1, 1])
    assert np.array_equal(trace[1:, 14:18], trace[:-1, 18:22])
    assert np.allclose(trace[:, 22:26].max(axis=0), meta["peak_hi"], rtol=0, atol=1e-8)
    assert abs(trace[:, 26:30].sum() + meta["external_J"] - meta["E_J"]) < 1e-8
    assert sha(trace.tobytes()) == row["trace_sha256"] == p["trace_sha"]
    for block in p["blocks"]:
        assert sha(archive.member(idx["blocks"][block], "blocks/" + block)) == block
    return dict(row, mapping_sha256=archive.map_for(key), plan_file_sha256=p["plan_sha"],
                trace_rows=len(trace), initial_C=trace[0, 14:18].tolist())


def load_restore(sources):
    file = sources / "ch4_unified_efficiency/restore.py"
    spec = importlib.util.spec_from_file_location("original_restore", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.restore


def nominations(available, archive):
    ordered = sorted(available, key=lambda row: (float(row["peak_C"]), float(row["t"]),
                                                  int(row["rep"]), row["plan"], row["certificate_sha256"]))
    chosen = []
    seen = set()
    for rule, cut in (("lowest_peak", 60), ("lowest_peak_by_40s", 40), ("lowest_remaining_peak", 60)):
        for row in ordered:
            if float(row["t"]) > cut:
                continue
            digest = archive.map_for(row["plan"])
            if digest not in seen:
                seen.add(digest)
                chosen.append((rule, row))
                break
    return chosen


def restore_formal(sources, work, out):
    start = perf_counter()
    found, audits, files = [], [], {}
    restore_fn = load_restore(sources)
    for study, (commit, axis, level, condition, ids) in SOURCES.items():
        src = sources / f"ch3_formal_{study}_evaluation"
        reg = sources / "ch4_independent_final/registration" if study == "ambient" else src / "inputs"
        checksums = dict(line.split("  ", 1)[::-1] for line in (src / "SHA256SUMS").read_text().splitlines())

        def verify(file):
            digest = sha_file(file)
            rel = file.relative_to(src).as_posix()
            assert checksums[rel] == digest, file
            files[str(file.relative_to(sources))] = dict(commit=commit, sha256=digest)

        tables = src / "results/tables"
        for name in ("cells.csv", "certificates.csv"):
            verify(tables / name)
        cells = {(r["case"], r["rep"]): r for r in table(tables / "cells.csv")
                 if int(r[axis]) == level and r["arm"] == "Proposed"}
        certs = [r for r in table(tables / "certificates.csv")
                 if int(r[axis]) == level and r["arm"] == "Proposed"]
        items = read(reg / "cases.json")["cases"]
        files[str((reg / "cases.json").relative_to(sources))] = dict(
            commit=commit, sha256=sha_file(reg / "cases.json"))
        for case_id in (*ids, *(("N02",) if study == "ambient" else ())):
            safe_gate = case_id not in ids
            obj, = [x for x in items if x["id"] == case_id and (study == "ambient" or x[axis] == level)]
            if study == "ambient":
                obj = dict(obj, ambient=level, case=obj["case"].rsplit("_T", 1)[0]+f"_T{level}")
            request_file = reg / "inputs" / obj["input"]
            assert sha_file(request_file) == obj["input_sha256"]
            files[str(request_file.relative_to(sources))] = dict(commit=commit, sha256=obj["input_sha256"])
            folder = src / "results/physical" / condition / case_id
            verify(folder / "index.json")
            index = read(folder / "index.json")
            pool = [r for r in certs if r["case"] == case_id and r["status"] == "HOT"
                    and r["eligible"] == "1" and float(r["slack_ms"]) >= 0
                    and float(r["t"]) <= 60 and cells[case_id, r["rep"]]["safe"] == "0"]
            if safe_gate:
                row = cells[case_id, "1"]
                assert row["safe"] == "1"
                pool = [row]
            available = [r for r in pool if r["plan"] in index["plans"]
                         and r["certificate_sha256"] in index["certificates"]
                         and r["trace_sha256"] == index["plans"][r["plan"]]["trace_sha"]]
            needed = set()
            for r in available:
                p = index["plans"][r["plan"]]
                needed.add(p["archive"])
                needed.add(index["certificates"][r["certificate_sha256"]][0])
                needed.update(index["blocks"][k] for k in p["blocks"])
            for part in sorted(needed):
                verify(folder / part)
            arc = Archive(folder, sorted(needed))
            try:
                selected = [("safe_gate", row)] if safe_gate else nominations(available, arc)
                for n, (rule, row) in enumerate(selected, 1):
                    key = "safe-gate" if safe_gate else f"{condition}-{case_id}-{n}"
                    actual = restore(arc, restore_fn, row, work / "seeds" / key, obj)
                    found.append(dict(id=key, rule=rule, study=study, condition=condition,
                                      archive_commit=commit, registry=str(reg.relative_to(sources)),
                                      object=obj, historical=actual))
                audits.append(dict(condition=condition, flow=case_id, checked=len(pool), available=len(available),
                                   missing_exact_evidence=len(pool)-len(available),
                                   mappings=len({arc.map_for(r["plan"]) for r in available}), selected=len(selected)))
            finally:
                arc.close()
    assert len([x for x in found if x["rule"] != "safe_gate"]) <= 18
    write(out / "selection.json", found)
    write(out / "archive_audit.json", dict(seconds=perf_counter()-start, cases=audits, source_files=files))
    return found


def restore_witness(history, registry, work, out):
    start = perf_counter()
    base = history / "out/evidence/C10"
    path, = (base / "historical").glob("8c6000fd*/trace_source.json")
    source = read(path)
    key = path.parent.name
    dest = work / "seeds/hot-gate"
    dest.mkdir(parents=True)
    for name, field in (("plan.json", "plan_sha"), ("certificate.json", "cert_sha")):
        body = (path.parent / name).read_bytes()
        assert sha(body) == source[field]
        (dest / name).write_bytes(body)
    with tarfile.open(work / "history" / source["archive"]) as pack:
        blocks = [zlib.decompress(pack.extractfile("blocks/"+b).read()) for b in source["blocks"]]
    assert [sha(b) for b in blocks] == source["blocks"]
    raw = b"".join(blocks)
    assert sha(raw) == source["trace_sha"]
    np.savez_compressed(dest / "trace.npz", events=np.frombuffer(raw, dtype="<f8").reshape(source["shape"]))
    expected, = (base / "computed" / key / "direct").rglob("certificate.json")
    label = read(dest / "plan.json")["case"]
    obj, = [o for o in read(registry / "cases.json")["cases"] if o["case"] == label]
    assert sha_file(registry / "inputs" / obj["input"]) == obj["input_sha256"]
    write(out / "witness_source.json", dict(source, seconds=perf_counter()-start, input_sha256=obj["input_sha256"],
                                           expected_plan=read(expected)["plan_sha256"]))
    return dict(id="hot-gate", study="witness", object=obj, historical=dict(
        plan=key, trace_sha256=source["trace_sha"], plan_file_sha256=source["plan_sha"],
        certificate_sha256=source["cert_sha"]), expected=read(expected))

"""Lossless, per-flow block archive compatible with ch4_unified_efficiency/restore.py."""
import io
import json
import tarfile
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np

from formal_data import HERE, PARTS, PEAKS, digest, dump, read_json


class PhysicalArchive:
    """Retain all distinct certificate byte strings, including repeated plan timings."""
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.plans = {}
        self.blocks = {}
        self.certificates = {}
        self.tar = None
        self.number = 0
        self.initial_C = read_json(HERE / "config/runtime_audit.json")["runtime"]["initial_C"]

    def _start(self):
        if self.tar is None or self.tar.offset >= 30_000_000:
            if self.tar is not None:
                self.tar.close()
            self.number += 1
            self.filename = f"part-{self.number:03d}.tar"
            self.tar = tarfile.open(self.folder / self.filename, "w")

    def _put(self, name, data, level=3):
        packed = zlib.compress(data, level)
        member = tarfile.TarInfo(name)
        member.size = len(packed)
        self.tar.addfile(member, io.BytesIO(packed))

    def add(self, folder, point, case):
        key = point["plan"]
        raw_plan = (folder / "plan.json").read_bytes()
        raw_cert = (folder / "certificate.json").read_bytes()
        plan, cert = json.loads(raw_plan), json.loads(raw_cert)
        met = cert["metrics"]
        assert digest(raw_plan.strip()) == cert["plan_sha256"] == key
        assert plan["case"] == case["case"] and len(plan["rows"]) == case["requests"] * 3
        assert all(len(row) == 3 for row in plan["rows"])
        assert point["J"] == met["E_J"] and point["bounds"] == met["E_bounds"]
        assert point["bounds"][0] <= point["J"] <= point["bounds"][1]
        assert point["status"] == met["status"] and point["slack"] == met["min_deadline_slack_ms"]
        assert point["peak"] == max(met["peak_hi"])
        if point["status"] == "SAFE":
            assert point["peak"] <= 80 and point["slack"] >= 0 and min(met["minimum_lo"]) >= 20
        assert abs(sum(met[k] for k in PARTS) - point["J"]) < 1e-8
        assert abs(met["external_J"] - 0.3 * case["horizon_ticks"] / 10000) < 1e-12
        assert abs(met["switch_J"] - len(cert["switches"]) * .0015) < 1e-12
        with np.load(folder / "trace.npz", allow_pickle=False) as data:
            events = data["events"]
        assert events.ndim == 2 and events.shape[1] == 31 and events.dtype == np.float64
        assert np.isfinite(events).all() and events[0, 0] == 0 and events[-1, 1] == case["horizon_ticks"]
        assert np.all(events[:, 1] > events[:, 0]) and np.array_equal(events[1:, 0], events[:-1, 1])
        assert np.array_equal(events[1:, 14:18], events[:-1, 18:22])
        assert np.allclose(events[0, 14:18], self.initial_C, atol=1e-10, rtol=0.)
        assert np.max(abs(np.max(events[:, 22:26], axis=0) - met["peak_hi"])) < 1e-8
        assert abs(events[:, 26:30].sum() + met["external_J"] - point["J"]) < 1e-8
        raw_trace_sha = digest(events.tobytes())
        raw_cert_sha = digest(raw_cert)
        if key in self.plans:
            record = self.plans[key]
            assert record["trace_sha"] == raw_trace_sha and record["plan_sha"] == digest(raw_plan)
            if raw_cert_sha not in self.certificates:
                self._start()
                member = "certificates/" + raw_cert_sha
                self._put(member, raw_cert)
                self.certificates[raw_cert_sha] = [self.filename, member]
        else:
            self._start()
            self._put(key + "/plan", raw_plan)
            self._put(key + "/certificate", raw_cert)
            self.certificates[raw_cert_sha] = [self.filename, key + "/certificate"]
            parts = []
            boundaries = np.arange(10000, case["horizon_ticks"], 10000)
            for block in np.split(events, np.searchsorted(events[:, 0], boundaries)):
                payload = block.tobytes()
                block_sha = digest(payload)
                parts.append(block_sha)
                if block_sha not in self.blocks:
                    self._put("blocks/" + block_sha, payload)
                    self.blocks[block_sha] = self.filename
            self.plans[key] = dict(archive=self.filename, plan_sha=digest(raw_plan), cert_sha=raw_cert_sha,
                                   trace_sha=raw_trace_sha, shape=list(events.shape), blocks=parts)
        return dict(certificate_sha256=raw_cert_sha, trace_sha256=raw_trace_sha,
                    **{k: met[k] for k in PARTS}, **dict(zip(PEAKS, met["peak_hi"])),
                    thermal_excess_C=max(0., point["peak"] - 80),
                    deadline_excess_ms=max(0., -point["slack"]))

    def finish(self):
        if self.tar:
            self.tar.close()
        dump(self.folder / "index.json", dict(plans=self.plans, blocks=self.blocks,
                                               certificates=self.certificates))


def verify_archive(folder):
    """Re-read compressed parts, reassemble every trace and compare raw byte hashes."""
    index = read_json(folder / "index.json")
    archives = {}
    try:
        def unpack(archive, member):
            if archive not in archives:
                archives[archive] = tarfile.open(folder / archive)
            return zlib.decompress(archives[archive].extractfile(member).read())

        @lru_cache(maxsize=180)
        def block(key):
            data = unpack(index["blocks"][key], "blocks/" + key)
            assert digest(data) == key
            return data

        for key, record in index["plans"].items():
            plan = unpack(record["archive"], key + "/plan")
            assert digest(plan.strip()) == key and digest(plan) == record["plan_sha"]
            trace = b"".join(block(k) for k in record["blocks"])
            assert len(trace) == int(np.prod(record["shape"])) * 8 and digest(trace) == record["trace_sha"]
        for key, location in index["certificates"].items():
            raw = unpack(*location)
            assert digest(raw) == key and json.loads(raw)["plan_sha256"] in index["plans"]
    finally:
        for archive in archives.values():
            archive.close()
    return len(index["plans"]), len(index["certificates"])

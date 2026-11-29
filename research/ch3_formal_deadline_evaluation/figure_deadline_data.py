"""Verified observations, request distributions and schedules used in the deadline figures."""
import csv
import gzip
import hashlib
import json
import sys
import tarfile
import time
import zlib
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "ch3_formal_energy_evaluation"
sys.path.insert(0, str(OLD))
from formal_data import ARMS, CASES, PARTS, PEAKS

OUT = HERE / "results"
LEVELS = (200, 300, 400)
CASES_BY_ID = {obj["id"]: obj for obj in CASES}
FLOWS = tuple(CASES_BY_ID)
TYPICAL = ("N02", "N09", "N12")
GROUPS = (("main", ARMS[:5]), ("aux", ("Proposed", *ARMS[5:])))
DOMAINS = ("cpu", "gpu", "npu")
RESOURCE_DOMAINS = ("cpu", "cpu", "gpu", "npu")
REQUEST_FIELDS = ("response_ms", "slack_ms", "response_ratio", "slack_ratio")
RESIDENCY_FIELDS = ("active_s", "idle_s", "transition_s")


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(row, column="arm"):
    return int(row["deadline_ms"]), row["case"], row[column]


def record_resources(stage, action):
    """Append one plotting or verification attempt, including attempts that stop early."""
    start, cpu = time.perf_counter(), time.process_time()
    entry = {"stage":stage, "passed":False}
    try:
        action()
        entry["passed"] = True
        if stage == "verify":
            check = json.loads((OUT / "figures/verification.json").read_bytes())
            entry["renderer_cpu_s"] = check["renderer_child_cpu_s"]
    finally:
        entry.update(cpu_s=time.process_time()-cpu, wall_s=time.perf_counter()-start)
        path = OUT / "figures/resources.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        ledger = json.loads(path.read_bytes()) if path.exists() else {"formal_calls":0, "attempts":[]}
        ledger["attempts"].append(entry)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes((json.dumps(ledger,ensure_ascii=False,indent=2)+"\n").encode("utf8"))
        temporary.replace(path)


@dataclass
class Physical:
    trace: np.ndarray
    units: list
    switches: list
    clocks: dict


class Data:
    def __init__(self):
        self.sources = set()
        verified = self.json(OUT / "verification.json")
        assert verified["passed"] and verified["registered"] == 756
        self.initial = self.json(OLD / "config/runtime_audit.json")["runtime"]["initial_C"]
        self.physical = {}
        self.inputs = {}
        self.reg = {(int(q["deadline_ms"]), q["id"]): q for q in self.json(HERE / "inputs/cases.json")["cases"]}
        assert set(self.reg) == {(level, case) for level in LEVELS for case in FLOWS}
        for (level, case), obj in self.reg.items():
            path = HERE / "inputs/inputs" / obj["input"]
            assert obj["tail_ms"] == 401 and obj["horizon_ticks"] == obj["windows"] * 10000 + 4010
            assert sha_file(path) == obj["input_sha256"]
            self.sources.add(path)
        self.tables = {}
        for name in ("cells", "flow_results", "representatives", "methods", "flow_pairs", "steps", "failed_candidates",
                     "fixed_deadline_energy", "fixed_pair_savings", "pair_subset_savings", "census", "frequency_residency"):
            self.tables[name] = list(self.csv(OUT / "tables" / (name + ".csv")))
        self.flow = {key(r): r for r in self.tables["flow_results"]}
        self.rep = {key(r): r for r in self.tables["representatives"]}
        self.pair = {key(r,"other"): r for r in self.tables["flow_pairs"]}
        self.cell = {(*key(r), int(r["rep"])): r for r in self.tables["cells"]}
        self.census = {(*key(r), int(r["rep"])): r["state"] for r in self.tables["census"]}
        assert len(self.flow) == len(self.rep) == 252 and len(self.census) == 756
        assert len(self.cell) == verified["observations"]
        self.runs = defaultdict(list)
        for r in self.tables["steps"]:
            self.runs[(*key(r), int(r["rep"]))].append((float(r["t"]), float(r["J"])))
        for cell, r in self.cell.items():
            points = self.runs.get(cell, [])
            assert bool(points) == (r["safe"] == "1")
            assert all(0 <= t <= 60 for t, _ in points)
            assert all(t1 <= t2 and j2 < j1 for (t1, j1), (t2, j2) in zip(points, points[1:]))
            if points:
                assert np.isclose(points[-1][1], float(r["J"]), rtol=0, atol=1e-8)
        self.fixed = {(r["arm"], int(r["deadline_ms"])): r for r in self.tables["fixed_deadline_energy"]}
        self.fixed_pairs = {(r["other"], int(r["deadline_ms"])): r for r in self.tables["fixed_pair_savings"]}
        self.double = {(r["other"], int(r["low_ms"]), int(r["high_ms"]), int(r["deadline_ms"])): r
                       for r in self.tables["pair_subset_savings"]}
        self.ghz = {}
        self.duration = {}
        for r in self.csv(HERE / "config/diagnostic_profiles.csv"):
            domain, k = r["domain"], int(r["opp_index"])
            self.ghz[domain,k] = float(Fraction(r["frequency_GHz_exact"]))
            self.duration[r["stage"],domain,k] = int(r["duration_ticks"])
        assert [sum(d == domain for d, _ in self.ghz) for domain in DOMAINS] == [3,10,3]
        self.read_frequency()
        self.read_requests()

    def csv(self, path):
        self.sources.add(path)
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)

    def json(self, path):
        self.sources.add(path)
        return json.loads(path.read_bytes())

    def representatives(self, level, arm, fixed):
        levels = LEVELS if fixed else (level,)
        return [case for case in FLOWS if all(int(self.flow[t,case,arm]["reliable"]) for t in levels)]

    def read_frequency(self):
        self.frequency = {}
        for r in self.tables["frequency_residency"]:
            ix = key(r)
            assert r["plan"] == self.rep[ix]["plan"] and int(r["rep"]) == int(self.rep[ix]["rep"])
            dom, k = r["domain"], int(r["opp_index"])
            assert np.isclose(self.ghz[dom,k], float(r["frequency_GHz"]))
            horizon = self.reg[ix[:2]]["horizon_ticks"] / 10000
            assert np.isclose(float(r["horizon_s"]), horizon)
            states = [float(r[name]) for name in RESIDENCY_FIELDS]
            assert min(states) >= 0 and abs(sum(states)-float(r["residency_s"])) < 1e-8
            n = sum(domain == dom for domain, _ in self.ghz)
            matrix = self.frequency.setdefault((*ix,dom), np.full((3,n),np.nan))
            assert np.isnan(matrix[:,k]).all()
            matrix[:,k] = 100 * np.array(states) / horizon
        for ix,r in self.rep.items():
            for dom in DOMAINS:
                matrix = self.frequency.get((*ix,dom))
                assert (matrix is not None) == bool(r["plan"])
                if matrix is not None:
                    assert np.isclose(matrix.sum(), 100, rtol=0, atol=1e-6)

    def read_requests(self):
        self.requests = {}
        for r in self.csv(OUT / "tables/request_metrics.csv.gz"):
            ix = key(r)
            rep = self.rep[ix]
            assert r["plan"] == rep["plan"] and int(r["rep"]) == int(rep["rep"])
            values = self.requests.get(ix)
            if values is None:
                values = np.full((int(self.reg[ix[:2]]["requests"]),len(REQUEST_FIELDS)), np.nan)
                self.requests[ix] = values
            request = int(r["request_id"])
            assert np.isnan(values[request,0])
            values[request] = [float(r[k]) for k in REQUEST_FIELDS]
        for ix, rep in self.rep.items():
            values = self.requests.get(ix)
            assert (values is not None) == bool(rep["plan"])
            if values is not None:
                assert np.isfinite(values).all() and values.min() >= -1e-8
                assert np.allclose(values[:,0]+values[:,1], ix[0], rtol=0, atol=1e-6)
                assert np.allclose(values[:,:2]/ix[0], values[:,2:], rtol=0, atol=1e-8)
                assert abs(values[:,1].min()-float(rep["slack_ms"])) < 1e-7

    def unpack(self, level, case, row):
        directory = OUT / "physical" / f"D{level}" / case
        db = self.json(directory / "index.json")
        plan = row["plan"]
        rec = db["plans"][plan]
        archives = defaultdict(set)
        archives[rec["archive"]].add(plan + "/plan")
        cert_archive, cert_member = db["certificates"][row["certificate_sha256"]]
        archives[cert_archive].add(cert_member)
        for block in rec["blocks"]:
            archives[db["blocks"][block]].add("blocks/" + block)
        payload = {}
        for archive, members in archives.items():
            path = directory / archive
            self.sources.add(path)
            with tarfile.open(path, "r|") as tf:
                for info in tf:
                    if info.name in members:
                        payload[info.name] = zlib.decompress(tf.extractfile(info).read())
        plan_bytes, cert_bytes = payload[plan + "/plan"], payload[cert_member]
        assert sha(plan_bytes.strip()) == plan and sha(plan_bytes) == rec["plan_sha"]
        assert sha(cert_bytes) == row["certificate_sha256"]
        raw = b"".join(payload["blocks/" + b] for b in rec["blocks"])
        assert sha(raw) == rec["trace_sha"] == row["trace_sha256"]
        return json.loads(plan_bytes), json.loads(cert_bytes), np.frombuffer(raw, dtype=np.float64).reshape(rec["shape"])

    def schedule(self, level, case, arm):
        ix = level, case, arm
        if ix in self.physical:
            return self.physical[ix]
        rep = self.rep[ix]
        if not rep["plan"]:
            return None
        obj = self.reg[level,case]
        horizon = obj["horizon_ticks"]
        cell = self.cell[level,case,arm,int(rep["rep"])]
        assert cell["plan"] == rep["plan"] and cell["certificate_sha256"] == rep["certificate_sha256"]
        plan, cert, trace = self.unpack(level,case,rep)
        m = cert["metrics"]
        assert cert["plan_sha256"] == rep["plan"] and m["status"] == "SAFE" and plan["case"] == obj["case"]
        assert abs(m["E_J"]-float(rep["J"])) < 1e-8 and abs(sum(m[k] for k in PARTS)-m["E_J"]) < 1e-8
        assert all(abs(m[k]-float(rep[k])) < 1e-8 for k in PARTS)
        assert np.allclose(m["peak_hi"],[float(rep[k]) for k in PEAKS],rtol=0,atol=1e-8)
        assert max(m["peak_hi"]) <= 80 and np.all(trace[:,18:22] <= np.array(m["peak_hi"])+1e-8)
        assert np.allclose(trace[0,14:18], self.initial, rtol=0, atol=1e-8)
        assert trace[0,0] == 0 and trace[-1,1] == horizon
        assert np.array_equal(trace[:-1,1],trace[1:,0]) and np.array_equal(trace[:-1,18:22],trace[1:,14:18])
        switches = cert["switches"]
        clocks, boundaries = {}, {}
        for j,domain in enumerate(DOMAINS):
            ends, states = [0], [0]
            for start, end, d, old, new in switches:
                if d == j:
                    assert ends[-1] <= start < end <= horizon and states[-1] == old
                    ends.append(end)
                    states.append(new)
            ends.append(horizon)
            states.append(states[-1])
            boundaries[domain] = ends, states
            clocks[domain] = np.array(ends)/10000, np.array([self.ghz[domain,k] for k in states])
            times = np.diff(ends)
            shares = self.frequency[*ix,domain].sum(axis=0)
            for k, pct in enumerate(shares):
                assert abs(pct-100*sum(times[np.asarray(states[:-1]) == k])/horizon) < 1e-7
        if (level,case) not in self.inputs:
            self.inputs[level,case] = list(self.csv(HERE / "inputs/inputs" / obj["input"]))
        reqs = self.inputs[level,case]
        units = [[] for _ in RESOURCE_DOMAINS]
        assert len(plan["rows"]) == len(reqs)*3
        for i,req in enumerate(reqs):
            prev = int(req["release_tick"])
            for stage, name in enumerate(("pre","main","post")):
                unit, k, start = plan["rows"][3*i+stage]
                domain = RESOURCE_DOMAINS[unit]
                end = start + self.duration[req["kind"]+"."+name,domain,k]
                ends, states = boundaries[domain]
                assert start >= prev and end <= horizon and k == states[bisect_right(ends,start)-1]
                units[unit].append((start,end,k,3*i+stage))
                prev = end
            assert prev <= int(req["deadline_tick"])
            assert abs(float(Fraction(prev,10)-Fraction(req["release_ms"]))-self.requests[ix][i,0]) < 1e-7
        for segments in units:
            segments.sort()
            assert all(a[1] <= b[0] for a,b in zip(segments,segments[1:]))
        self.physical[ix] = Physical(trace,units,switches,clocks)
        return self.physical[ix]

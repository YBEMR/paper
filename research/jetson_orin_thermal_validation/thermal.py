"""Fixed protocol, inherited electrical inputs, and linear thermal operators."""

import csv
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
MVP_DIR = HERE.with_name("jetson_orin_reference_mvp")
sys.path.insert(0, str(MVP_DIR))
import model as mvp

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TOL = 1e-8
AMBIENTS = PROTOCOL["ambient_c"]
EXTERNAL = PROTOCOL["external_k_per_w"]
LOADS = PROTOCOL["loads_b_per_s"]
MODEL_SPECS = PROTOCOL["models"]
LOCAL_NAMES = ("cpu", "gpu", "dla")


def write_csv(output, name, rows, compressed=False):
    """Use stable headers and LF on all platforms. Optional gzip has no timestamp."""
    keys = list(dict.fromkeys(key for row in rows for key in row))
    if compressed:
        from io import StringIO
        stream = StringIO(newline="")
    else:
        stream = (output / (name + ".csv")).open("w", newline="", encoding="utf-8")
    with stream:
        writer = csv.DictWriter(stream, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: format(value, ".11g") if isinstance(value, (float, np.floating))
                             else value for key, value in row.items()})
        if compressed:
            (output / (name + ".csv.gz")).write_bytes(gzip.compress(stream.getvalue().encode("utf-8"), mtime=0))


def stage_node_fields(values, net, prefix=""):
    return {prefix + name + "_c": value for name, value in zip(net.names, values)}


def inherited_inputs(overrides=None):
    options = mvp.NOMINAL | (overrides or {})
    return {load: mvp.candidates(load, options) for load in LOADS}


def budget(watts, alpha=0, multiplier=1):
    return watts * multiplier * (1 + alpha * (mvp.LIMIT - mvp.REFERENCE)) + mvp.PLATFORM["budget_reserve_w"]


def valid_indices(data, alpha=0, multiplier=1):
    return np.flatnonzero(data["capacity"] & (budget(data["nominal_peak"], alpha, multiplier)
                                             <= mvp.PLATFORM["budget_w"] + TOL))


def action(data, index):
    return dict(a_dla=int(data["a"][index]), b_dla=int(data["b"][index]),
                gpu_mhz=float(data["gpu"][index]), dla_mhz=float(data["dla"][index]))


def rc_rl(share):
    balanced, concentrated = PROTOCOL["theta_jp_k_per_w"]
    rl = (concentrated - balanced) / (1 - share)
    return concentrated - rl, rl


@dataclass(frozen=True)
class Network:
    label: str
    names: tuple
    c: np.ndarray
    g: np.ndarray
    rpa: float
    rc: float
    rl: float
    bypass: float

    @property
    def ttp(self):
        return self.names.index("ttp")

    def power(self, increments, multiplier=1):
        """Convert inherited CPU/GPU/DLA module increments to nodal power."""
        base = mvp.heat_sources(increments, mvp.NOMINAL, len(self.names))
        direct_w = self.bypass * mvp.POWER["background_w"] * mvp.NOMINAL["background_fractions"][3]
        base[..., 3] -= direct_w
        base[..., self.ttp] += direct_w
        assert np.all(base >= -TOL)
        return multiplier * base


def network(label, rpa, internal_fraction=None, scale=1):
    spec = MODEL_SPECS[label]
    size = spec["nodes"]
    if size in (4, 5):
        c, g = mvp.thermal_network(size, mvp.NOMINAL | {"r_pa": rpa, "capacity_scale": scale})
        names = LOCAL_NAMES + ("ttp",) + (("sink",) if size == 5 else ())
        return Network(label, names, c, g, rpa, 0, mvp.NOMINAL["r_jp_lump"], 0)
    share = spec["balanced_local_share"]
    rc, rl = rc_rl(share)
    cap = mvp.THERMAL["cap_j_per_k_5"]
    fraction = PROTOCOL["nominal_internal_capacity_fraction"] if internal_fraction is None else internal_fraction
    c = scale * np.array([*cap[:3], cap[3] * fraction, cap[3] * (1 - fraction), cap[4]])
    g = np.zeros((size, size))

    def link(i, j, r):
        vector = np.eye(size)[i] - np.eye(size)[j]
        g[:] += np.outer(vector, vector) / r

    for i in range(3):
        link(i, 3, rl)
    link(3, 4, rc)
    split = mvp.THERMAL["plate_sink_r_fraction"]
    link(4, 5, rpa * split)
    g[5, 5] += 1 / (rpa * (1 - split))
    return Network(label, LOCAL_NAMES + ("internal", "ttp", "sink"), c, g, rpa, rc, rl,
                   spec["shared_background_bypass"])


@dataclass(frozen=True)
class Dynamics:
    """Exact fixed-power flow in the symmetric heat-capacity basis."""

    net: Network
    lam: np.ndarray
    forward: np.ndarray
    reverse: np.ndarray

    @classmethod
    def from_network(cls, net):
        root = np.sqrt(net.c)
        lam, vectors = np.linalg.eigh(-net.g / np.outer(root, root))
        assert max(lam) < 0
        return cls(net, lam, root[:, None] * vectors, vectors.T / root[None, :])

    def kernel(self, times):
        """Map row-vector heat input to temperature rise from a step."""
        times = np.atleast_1d(times)
        integrals = np.expm1(times[:, None] * self.lam) / self.lam
        return (self.forward[None, :, :] / self.net.c[None, :, None]
                * integrals[:, None, :]) @ self.reverse

    def transfer(self, time):
        return (self.forward * np.exp(time * self.lam)[None, :]) @ self.reverse

    def advance(self, initial, heat, time, ambient):
        return ambient + (initial - ambient) @ self.transfer(time) + heat @ self.kernel(time)[0]


def check_steady(net, heat, temp, ambient, alpha):
    assert np.all(net.c > 0)
    assert np.linalg.eigvalsh(net.g - np.diag(alpha * np.max(heat, axis=0)))[0] > 0
    assert np.all(heat >= -TOL) and np.all(temp >= ambient - TOL)
    actual = heat * (1 + alpha * (temp - mvp.REFERENCE))
    residual = (temp - ambient) @ net.g - actual
    assert np.max(np.abs(residual)) < TOL
    rejection = (temp - ambient) @ net.g.sum(axis=1)
    assert np.allclose(rejection, actual.sum(axis=-1), atol=TOL)
    assert np.all(temp[:, :3] >= temp[:, net.ttp, None] - TOL)
    if "internal" in net.names:
        assert np.all(temp[:, :3] >= temp[:, 3, None] - TOL)
        assert np.all(temp[:, 3] >= temp[:, net.ttp] - TOL)
    assert np.all(temp[:, net.ttp] >= temp[:, -1] - TOL)
    return actual.sum(axis=1), float(np.max(np.abs(residual)))


def reference_checks():
    rows = []
    reference = PROTOCOL["theta_jp_k_per_w"]
    rpa = PROTOCOL["theta_pa_example_k_per_w"]
    for label, spec in MODEL_SPECS.items():
        net = network(label, rpa)
        expected_capacity = (sum(mvp.THERMAL["cap_j_per_k_4"]) if label == "mvp4"
                             else sum(mvp.THERMAL["cap_j_per_k_5"]))
        assert np.isclose(sum(net.c), expected_capacity)
        for name, share in (("balance_equal", 1/3), ("balance_shared", .20),
                            ("concentrated_cpu", None), ("concentrated_gpu", None),
                            ("concentrated_dla", None), ("operating_background_route", None)):
            heat = np.zeros(len(net.names))
            if share is not None:
                heat[:3] = 50 * share
                heat[3] = 50 - heat.sum()
            elif name == "operating_background_route":
                heat = net.power(np.array([0, 50 - mvp.POWER["background_w"], 0]))
            else:
                heat[LOCAL_NAMES.index(name.split("_")[-1])] = 50
            temp = mvp.steady(heat[None, :], 50, net.g, 0)
            _, residual = check_steady(net, heat[None, :], temp, 50, 0)
            temp = temp[0]
            theta = (temp[:3].max() - temp[net.ttp]) / 50
            matching = share is not None and spec["balanced_local_share"] == share
            target = reference[0] if matching else reference[1] if name.startswith("concentrated") else None
            if spec["nodes"] == 6 and target is not None:
                assert np.isclose(theta, target)
                if matching:
                    assert np.isclose(temp[net.ttp], 79) and np.isclose(max(temp[:3]), 97)
            assert np.isclose(heat.sum(), 50)
            flow = Dynamics.from_network(net)
            assert np.allclose(flow.kernel(3000)[0], np.linalg.inv(net.g), atol=TOL)
            rows.append(dict(model=label, reference=name, rc_k_per_w=net.rc, rl_k_per_w=net.rl,
                             heat_w=heat.sum(), effective_jp_k_per_w=theta, reference_k_per_w=target,
                             hotspot_c=max(temp[:3]), residual_w=residual, total_c_j_per_k=sum(net.c),
                             slowest_tau_s=-1/flow.lam[-1], **stage_node_fields(temp, net)))
    for label in ("tdg_equal", "tdg_shared", "tdg_bypass"):
        for case, (fraction, scale) in PROTOCOL["capacity_sensitivity"].items():
            net = network(label, rpa, fraction, scale)
            flow = Dynamics.from_network(net)
            assert np.isclose(sum(net.c), 75 * scale)
            rows.append(dict(model=label, reference=case, rc_k_per_w=net.rc, rl_k_per_w=net.rl,
                             total_c_j_per_k=sum(net.c), internal_capacity=net.c[3],
                             ttp_capacity=net.c[4], slowest_tau_s=-1/flow.lam[-1]))
    return rows

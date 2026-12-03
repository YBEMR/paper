"""Adapters to the frozen schedule and independent thermal certificates."""

from dataclasses import fields
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "jetson_orin32_model_simplification"))
from model import Action, compile_checked, csv_rows, ledger, save, setup, snapshot
from engine import Stream, Schedule, PROTOCOL, GUARD, clocks, stages, EPS, metrics
from runtime import kernel, frequency_at
from precheck import canonical_period
from preflight import independent_finite
from startup_audit import run_one, crosscheck
from thermal import Thermal, certificate_period, readings, verify_schedule, LIMIT


INDEPENDENT = compile_checked(independent_finite, dict(independent_finite.__globals__),
    [("problem.horizon+TAIL", "problem.horizon+problem.tail")])


def validate_legacy(rows, frozen, output):
    lookup = {(r["mode"], r["rpa"], r["b"]): r for r in rows if r["a"] == "40"}
    checks = []
    for before in csv_rows(frozen / "results/steady_archive.csv"):
        if not before["variant"].startswith("nominal_"):
            continue
        after = lookup[(before["mode"], before["rpa"], before["b_per_s"])]
        assert all(after[k] == before[k] for k in ("category", "admissible", "safe_quotas")), (before, after)
        deviations = {key: abs(float(after[key]) - float(before[old])) for key, old in (
            ("energy_avg_w", "energy_j"), ("energy_hot_c", "energy_hot_c"), ("energy_ttp_c", "energy_ttp_c"),
            ("safe_avg_w", "safe_j"), ("safe_hot_c", "safe_hot_c"), ("safe_ttp_c", "safe_ttp_c"))}
        assert max(deviations.values()) < 1e-7, deviations
        checks.append(dict(mode=after["mode"], rpa=after["rpa"], a=40, b=after["b"],
                           matched_quotas=after["admissible"], max_difference=max(deviations.values())))
    assert len(checks) == 12
    save(output, "frozen_regression", checks)


def stream(phases):
    """The original B profile, with arbitrary integer rates per second."""
    entries = []
    start = 0
    spec = PROTOCOL["profiles"]["B"]
    for a_rate, b_rate, seconds in phases:
        assert seconds % 2 == 0 and spec["span"] == 2 and spec["cut_phase"] == 0
        for tile in range(start, start + seconds, 2):
            for kind, count in enumerate((a_rate, b_rate)):
                for request in range(2 * count):
                    release = tile + GUARD + (request + (.37 if kind else 0)) * spec["span"] / (2 * count)
                    cohort = int(np.floor(release + 1e-12))
                    entries.append((cohort, kind, request % count, release, count))
        start += seconds
    cohort, kind, ordinal, release, count = np.asarray(sorted(entries)).T
    return Stream(release, release + .3, kind.astype(np.int64), count.astype(np.int64),
                  ordinal.astype(np.int64), cohort.astype(np.int64), cohort + 1, float(start), 0.)


class Physical:
    def __init__(self, case):
        self.el, self.net, self.bypass = setup(case["inputs"])
        self.thermal = Thermal(self.net, self.el, self.bypass)
        self.gpus = tuple(self.el.op["gpu"])
        self.dlas = tuple(self.el.op["dla"])
        self.lookup = {}
        shape = (len(self.gpus), len(self.dlas), 2, 2, 4)
        self.dt, self.w = np.zeros(shape), np.zeros(shape)
        assert np.allclose(self.net.g, case["thermal_conductance_w_per_k"], atol=1e-12, rtol=0)
        assert np.array_equal(self.net.c, case["capacity_j_per_k"])
        for action in case["actions"]:
            g, d = action["gpu_mhz"], action["dla_mhz"]
            i, j = self.gpus.index(g), self.dlas.index(d)
            self.lookup[g, d] = (i, j)
            self.dt[i, j], self.w[i, j], self.lane = stages(self.el, Action(g, d, 0, 0))
            for actual, frozen in ((self.dt[i, j], action["stage_second"]),
                                   (self.w[i, j], action["increment_w"]), (self.lane, action["lane"]),
                                   (self.el.base_w(g, d, self.bypass), action["base_w_by_node"])):
                assert np.allclose(actual, frozen, atol=1e-12, rtol=0)


class Replay:
    tail = .3

    def __init__(self, model, phases, history=None, steady_clocks=None):
        self.model = model
        self.el, self.net, self.thermal, self.bypass = model.el, model.net, model.thermal, model.bypass
        self.offset = 4. if history else 0.
        start = () if history is None else ((*history["rates"], 4),)
        self.stream = stream(start + tuple(phases))
        self.horizon = self.stream.horizon - self.offset
        self.history = history
        self.prefix = () if history is None else (history["action"],) * int(self.offset)
        self.initial = (steady_clocks or clocks(self.el)) if history is None else history["action"].freq
        self.y0 = self.thermal.initial if history is None else self.thermal.to_modes(np.asarray(history["temperature"]))
        self.init = np.array(model.lookup[self.initial], dtype=np.int64)
        self.cohorts = np.searchsorted(self.stream.cohort, np.arange(int(self.stream.horizon) + 1))

    def make(self, actions):
        actions = self.prefix + tuple(actions)
        count = self.cohorts[len(actions)]
        data = {field.name: getattr(self.stream, field.name)[:count] for field in fields(Stream)
                if field.name not in ("horizon", "phase")}
        s = Stream(**data, horizon=float(len(actions)), phase=0.)
        quota = np.array([(a.a, a.b) for a in actions])
        q = quota[s.cohort, s.kind]
        assert np.all(q <= s.load)
        # Exact integer form of the inherited uniform interleaving.
        m = ((s.ordinal + 1) * q // s.load > s.ordinal * q // s.load).astype(np.int64)
        grouped = np.bincount(2 * s.cohort + s.kind, weights=m, minlength=2 * len(actions))
        assert np.array_equal(grouped, quota.ravel())
        p = self.model
        freqs = np.asarray([p.lookup[a.freq] for a in actions], dtype=np.int64)
        ready, start, end, watts, switches = kernel(s.release, s.kind, m,
            np.arange(len(actions), dtype=float), freqs, self.init, p.dt, p.w, p.lane, GUARD)
        switches = [(t, u, r, (p.gpus if r == 1 else p.dlas)[i]) for t, u, r, i in switches]
        return Schedule(s, m, ready, start, end, p.lane[s.kind, m], watts, switches, self.initial)

    def slice(self, schedule, left, right):
        return ledger(schedule, self.el, self.bypass, self.offset + left, self.offset + right)

    def check(self, schedule, keep=False, certify=False):
        slack = schedule.stream.deadline - schedule.end[:, 3]
        verify_schedule(schedule, deadline_relevant=False)
        data = metrics(schedule, self.offset, self.offset + self.horizon)
        data["inherited_deadline_misses"] = int((slack[schedule.stream.release < self.offset] < -EPS).sum())
        data["switches"] = sum(u > self.offset + EPS for _, u, _, _ in schedule.switches)
        data["seam_pending"] = len(snapshot(schedule, self.offset)) if self.history else 0
        data["minimum_inclusive_slack_s"] = float(slack.min())
        if self.history:
            assert snapshot(schedule, self.offset) == self.history["pending"]
            assert frequency_at(schedule, self.offset - 1e-8) == self.history["action"].freq
        if slack.min() < -EPS:
            return data | dict(status="deadline"), None
        L = self.slice(schedule, 0, self.horizon + self.tail)
        final, low, high, energy, trace = self.thermal.run(L, self.y0, keep)
        peak = float(L[2].sum(axis=1).max())
        reading = readings(low, high, peak, energy)
        data.update(reading)
        if self.history:
            _, lo, hi, _, _ = self.thermal.run(L, self.thermal.initial)
            data["same_ledger_idle_initial_only"] = readings(lo, hi, peak, energy)["status"]
        if certify:
            data.update(INDEPENDENT(self, schedule, L, reading))
            data["midpoint_power_residual_w"] = crosscheck(schedule, L, self.el, self.bypass)
            # Heat storage plus rejected heat closes the module energy ledger.
            thermal = self.thermal
            # Integrate the linear sink loss through the conductance equation.
            temperature_delta = thermal.to_temp(final) - thermal.to_temp(self.y0)
            integrated_power = (L[1] - L[0]) @ L[2]
            integrated_rise = np.linalg.solve(self.net.g, integrated_power - self.net.c * temperature_delta)
            rejection = float(self.net.g.sum(axis=1) @ integrated_rise)
            data["energy_conservation_error_j"] = abs(energy - rejection - float(self.net.c @ temperature_delta))
        return data, (L, trace) if keep else None


def period(model, rates, action, startup=False, replay=None):
    if replay is None:
        p = Replay(model, ((*rates, 12),))
        s = p.make([action] * 12)
    else:
        p, s = replay
    if np.any(s.end[:, 3] > s.stream.deadline + EPS):
        return dict(period_status="deadline")
    if not canonical_period(s, 4., 2.):
        return dict(period_status="no_recurrence")
    values = certificate_period(s, p.thermal, 4., 2.)
    if values is None:
        return dict(period_status="no_recurrence")
    result = {"period_" + k: values[k] for k in ("status", "hot_hi", "ttp_hi", "power_w", "posterior99")}
    if not startup or values["status"] != "safe" or values["startup_status"] != "safe":
        return result
    confirm = run_one(s, p.el, p.net, p.bypass, 4., 2.)
    if confirm["independent_period"] != "safe" or confirm["independent_startup"] != "safe":
        return result | confirm
    thermal = p.thermal
    tau = float(-1 / thermal.rate[-1])
    duration = int(np.ceil(5 * tau / 2)) * 2
    stable = thermal.fixed_point(p.slice(s, 4, 6))
    initial = thermal.run(p.slice(s, 0, 4))[0]
    state = stable + np.exp((duration - 4) * thermal.rate) * (initial - stable)
    # Check the finite legal history against the peak certified over its complete startup.
    temperature = thermal.to_temp(state)
    assert np.all(temperature <= LIMIT + EPS)
    assert frequency_at(s, 4. - 1e-8) == action.freq
    return result | confirm | dict(temperature=temperature.tolist(), history_s=duration, slow_tau_s=tau,
                                   action=action, rates=rates, pending=snapshot(s, 4))

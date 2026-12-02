"""Common finite action domain and continuous task-event verification."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import product

import numpy as np

from thermal import (LOADS, PROTOCOL, TOL, Dynamics, action, budget, mvp, network,
                     stage_node_fields, valid_indices)

EVENT = PROTOCOL["event"]
A_RATE = mvp.CONFIG["loads"]["A_per_s"]
WINDOW = mvp.PLATFORM["window_s"]


@dataclass(frozen=True)
class Choice:
    gpu: float
    dla: float
    a_dla: int
    b_dla: int

    @property
    def clocks(self):
        return self.gpu, self.dla

    def fields(self):
        return dict(gpu_mhz=self.gpu, dla_mhz=self.dla, a_dla=self.a_dla, b_dla=self.b_dla)


def choice_from(data, index, rate):
    fields = action(data, index)
    a, b = fields["a_dla"], fields["b_dla"]
    gpu = fields["gpu_mhz"] if a + b < A_RATE + rate else 0
    dla = fields["dla_mhz"] if a + b else 0
    return Choice(gpu, dla, a, b)


@dataclass
class Timetable:
    choice: Choice
    power_times: np.ndarray
    increments: np.ndarray
    total_w: np.ndarray
    events: list
    tasks: list
    energy: float
    switches: int
    margin_s: float


@lru_cache(maxsize=None)
def timetable(rate, choice, previous):
    """FIFO resources and piecewise constant power from actual task intervals."""
    rates, quotas = (A_RATE, rate), (choice.a_dla, choice.b_dla)
    changed = tuple(before != after for before, after in zip(previous, choice.clocks))
    withdrawal = EVENT["frequency_switch_s"]
    switch_j = EVENT["frequency_switch_j"]
    durations = [mvp.latency(device, clock, mvp.NOMINAL) if clock else np.zeros(2)
                 for device, clock in zip(("gpu", "dla"), choice.clocks)]
    increments = [mvp.bounds(device, clock) if clock else np.zeros(2)
                  for device, clock in zip(("gpu", "dla"), choice.clocks)]
    idle = [mvp.NOMINAL["idle_fraction"] * endpoint[0] for endpoint in increments]
    busy_delta = [end[1] - base for end, base in zip(increments, idle)]
    events = [(0., index + 1, switch_j / withdrawal, withdrawal)
              for index, diff in enumerate(changed) if diff]
    releases = []
    for task, (count, quota) in enumerate(zip(rates, quotas)):
        for j in range(count):
            release = EVENT["release_span_s"] * (j + EVENT["release_offset"][task]) / count
            task_id = f"{'AB'[task]}-{j+1:03d}"
            via = int((j+1) * quota // count > j * quota // count)
            deadline = min(WINDOW, release + EVENT["relative_deadline_s"][task])
            releases.append((release, task_id, task, via, deadline))
    tasks = []
    pre_free = 0.
    main_free = [withdrawal * diff for diff in changed]
    cpu_active = mvp.POWER["cpu_high_w"] / 2
    for release, task_id, kind, via, deadline in sorted(releases):
        pre_start = max(release, pre_free)
        pre_free = pre_start + mvp.NOMINAL["pre_ms"][kind] / 1000
        main_start = max(pre_free, main_free[via])
        main_end = main_start + (durations[via][kind] + mvp.NOMINAL["handoff_ms"][kind]) / 1000
        main_free[via] = main_end
        events.extend([(pre_start, 0, cpu_active, pre_free), (main_start, via + 1, busy_delta[via], main_end)])
        tasks.append(dict(id=task_id, release_s=release, deadline_s=deadline, device=("gpu", "dla")[via],
                          pre_start_s=pre_start, pre_end_s=pre_free,
                          main_start_s=main_start, main_end_s=main_end))
    post_free = 0.
    for row in sorted(tasks, key=lambda task: (task["main_end_s"], task["id"])):
        post_start = max(post_free, row["main_end_s"])
        post_free = post_start + mvp.NOMINAL["post_ms"][int(row["id"][0] == "B")] / 1000
        row.update(post_start_s=post_start, finish_s=post_free, slack_s=row["deadline_s"]-post_free)
        events.append((post_start, 0, cpu_active, post_free))
    margin = min(row["slack_s"] for row in tasks)
    if margin < -TOL:
        return None
    assert len(tasks) == sum(rates) and sum(row["device"] == "dla" for row in tasks) == sum(quotas)
    assert all(row["finish_s"] <= WINDOW + TOL for row in tasks)
    assert all(row["release_s"] - TOL <= row["pre_start_s"] < row["pre_end_s"] <= row["main_start_s"]
               < row["main_end_s"] <= row["post_start_s"] < row["finish_s"] for row in tasks)
    deltas = {0.: np.zeros(3), WINDOW: np.zeros(3)}
    for start, domain, watts, end in events:
        assert 0 <= start < end <= WINDOW + TOL
        deltas.setdefault(start, np.zeros(3))[domain] += watts
        deltas.setdefault(min(WINDOW, end), np.zeros(3))[domain] -= watts
    times = np.array(sorted(deltas))
    powers = np.cumsum([deltas[time] for time in times[:-1]], axis=0) + np.array([0., *idle])
    assert powers.min() >= -TOL
    powers = np.maximum(0, powers)
    total = powers.sum(axis=1) + mvp.POWER["background_w"]
    if np.max(budget(total)) > mvp.PLATFORM["budget_w"] + TOL:
        return None
    energy = np.diff(times) @ total
    expected = mvp.POWER["background_w"] + sum(idle) + sum((hi-lo)*w for lo, _, w, hi in events)
    assert abs(energy - expected) <= TOL
    return Timetable(choice, times, powers, total, events, tasks, energy, sum(changed), margin)


def build_menu(data, rate):
    idx = valid_indices(data)
    energy = data["phase_w"]
    busiest = data["occupied"][:, 2:].max(axis=1)
    ordered = idx[np.lexsort((busiest[idx], energy[idx]))]
    menus, seen_pairs, no_switch = [], set(), set()

    def build(index):
        q = choice_from(data, index, rate)
        return q, timetable(rate, q, q.clocks)

    for i in ordered:
        q = choice_from(data, i, rate)
        if q.clocks in seen_pairs or q in no_switch:
            continue
        no_switch.add(q)
        q, sch = build(i)
        if sch is not None:
            assert np.isclose(sch.energy, energy[i])
            menus.append(("energy_distinct_pair", q))
            seen_pairs.add(q.clocks)
            if len(menus) == EVENT["menu_best_distinct_clock_pairs"]:
                break
    used = {q for _, q in menus}
    limits = idx[np.lexsort((energy[idx], busiest[idx]))]
    balanced = 0
    for i in limits:
        if balanced >= EVENT["menu_extra_min_max_util"]:
            break
        q, sch = build(i)
        if q not in used and sch is not None:
            menus.append(("capacity_balance", q))
            used.add(q)
            balanced += 1
    best = menus[0][1]
    alternate = 0
    for i in ordered:
        if alternate >= EVENT["menu_extra_alt_quota"]:
            break
        q = choice_from(data, i, rate)
        if q.clocks == best.clocks and q not in used and (
            abs(q.b_dla-best.b_dla) >= 2 or abs(q.a_dla-best.a_dla) >= 8
        ):
            q, sch = build(i)
            if sch is not None:
                menus.append(("same_pair_alternate_quota", q))
                used.add(q)
                alternate += 1
    return menus


@dataclass
class ThermalProfile:
    schedule: Timetable
    source: np.ndarray
    decay: np.ndarray
    forced: np.ndarray


@dataclass
class Check:
    safe: bool
    above: bool
    end: np.ndarray
    sample: float
    upper: float
    values: np.ndarray


def make_profile(dyn, schedule):
    times = schedule.power_times
    heat = dyn.net.power(schedule.increments)
    assert np.allclose(heat.sum(axis=1), schedule.total_w)
    step = np.diff(times)[:, None] * dyn.lam
    modal_source = (heat / dyn.net.c) @ dyn.forward
    forced = np.zeros_like(heat, shape=(len(times), heat.shape[1]))
    increments = modal_source * (np.expm1(step) / dyn.lam)
    step_decay = np.exp(step)
    for i, (decay, value) in enumerate(zip(step_decay, increments)):
        forced[i+1] = forced[i] * decay + value
    return ThermalProfile(schedule, heat, np.exp(times[:, None] * dyn.lam), forced)


def temperature_check(dyn, profile, ambient, state):
    values = ambient + (profile.decay * ((state - ambient) @ dyn.forward) + profile.forced) @ dyn.reverse
    dt = np.diff(profile.schedule.power_times)
    endpoint_peaks = values[:, :3].max(axis=1)
    residuals = (profile.source - (values[:-1] - ambient) @ dyn.net.g) / dyn.net.c
    rates = np.max(np.abs(residuals), axis=1)
    approx = np.maximum(endpoint_peaks[:-1], endpoint_peaks[1:]) + 0.5 * dt * rates
    sampled = float(endpoint_peaks.max())
    upper = float(approx.max())
    if sampled > mvp.LIMIT + TOL:
        return Check(False, True, values[-1], sampled, upper, values)
    if upper <= mvp.LIMIT - TOL:
        return Check(True, False, values[-1], sampled, upper, values)

    def subdivide(left, right, heat, length):
        peak = max(left[:3].max(), right[:3].max())
        rate = np.max(np.abs((heat - (left-ambient) @ dyn.net.g) / dyn.net.c))
        bound = peak + rate * length / 2
        if peak > mvp.LIMIT + TOL or bound <= mvp.LIMIT - TOL or length <= EVENT["minimum_cert_interval_s"]:
            return peak, bound
        middle = dyn.advance(left, heat, length/2, ambient)
        p1, u1 = subdivide(left, middle, heat, length/2)
        p2, u2 = subdivide(middle, right, heat, length/2)
        return max(p1, p2), max(u1, u2)

    refined = approx.copy()
    for i in np.flatnonzero(approx > mvp.LIMIT - TOL):
        found, refined[i] = subdivide(values[i], values[i+1], profile.source[i], dt[i])
        sampled = max(sampled, found)
    upper = float(refined.max())
    return Check(upper <= mvp.LIMIT - TOL, sampled > mvp.LIMIT + TOL, values[-1], sampled, upper, values)


class EventDomain:
    def __init__(self, net, ambient, menu):
        self.net = net
        self.dyn = Dynamics.from_network(net)
        self.ambient = ambient
        self.menu = menu
        self.loads = EVENT["decision_loads_b_per_s"]
        self.profiles = {}

    def profile(self, rate, q, previous):
        key = rate, q, previous
        if key not in self.profiles:
            schedule = timetable(rate, q, previous)
            self.profiles[key] = make_profile(self.dyn, schedule) if schedule is not None else None
        return self.profiles[key]

    def choices(self, rate, previous):
        for _, q in self.menu[rate]:
            profile = self.profile(rate, q, previous)
            if profile is not None:
                yield profile

    def check(self, profile, state):
        return temperature_check(self.dyn, profile, self.ambient, state)

    def periodic(self, rate):
        profiles = [self.profile(rate, q, q.clocks) for _, q in self.menu[rate]]
        profile = min(profiles, key=lambda record: record.schedule.energy)
        forcing = profile.forced[-1] @ self.dyn.reverse
        state = self.ambient + np.linalg.solve((np.eye(len(forcing)) - self.dyn.transfer(WINDOW)).T, forcing)
        verification = self.check(profile, state)
        assert np.allclose(state, verification.end, atol=TOL)
        return verification, profile

    def initial(self, history):
        if history == "cold":
            return np.full(len(self.net.c), self.ambient, dtype=float), (0, 0), "certified", [], 0
        last = 0
        rate = 60 if history == "medium_periodic" else 20
        check, profile = self.periodic(rate)
        state = check.end
        q = profile.schedule.choice
        records = [(-1, rate, profile, check)]
        if not check.safe:
            return state, q.clocks, "prior_over_limit" if check.above else "prior_unresolved", records, last
        count = int(history.split("_")[-1][:-1]) if "_plus_" in history else 0
        if count:
            rate = 100
            for second in range(count):
                available = list(self.choices(rate, q.clocks))
                if not available:
                    return state, q.clocks, "prior_no_task_plan", records, last
                profile = min(available, key=lambda record: record.schedule.energy)
                check = self.check(profile, state)
                state = check.end
                q = profile.schedule.choice
                records.append((second, rate, profile, check))
                last += 1
                if not check.safe:
                    return state, q.clocks, "prior_over_limit" if check.above else "prior_unresolved", records, last
        return state, q.clocks, "certified", records, last

    def minimum_energy(self, previous):
        @lru_cache(maxsize=None)
        def remaining(index, clocks):
            if index == len(self.loads):
                return 0., ()
            best = np.inf, ()
            for profile in self.choices(self.loads[index], clocks):
                future, path = remaining(index+1, profile.schedule.choice.clocks)
                total = profile.schedule.energy + future
                if total < best[0] - TOL:
                    best = total, (profile, *path)
            return best
        return remaining(0, previous)

    def replay(self, path, state):
        records = []
        for index, (rate, profile) in enumerate(zip(self.loads, path)):
            result = self.check(profile, state)
            records.append((index, rate, profile, result))
            state = result.end
        return records

    def greedy(self, previous, state):
        records = []
        for index, rate in enumerate(self.loads):
            available = sorted(self.choices(rate, previous), key=lambda item: item.schedule.energy)
            for profile in available:
                check = self.check(profile, state)
                if check.safe:
                    break
            else:
                break
            records.append((index, rate, profile, check))
            state = check.end
            previous = profile.schedule.choice.clocks
        return records

    def joint(self, previous, state, ignoring):
        baseline_path = self.replay(ignoring, state)
        if len(baseline_path) == len(self.loads) and all(check.safe for _, _, _, check in baseline_path):
            return baseline_path, 0
        best_energy, best = np.inf, []
        attempted = 0

        def visit(index, clocks, current, energy, prefix):
            nonlocal best_energy, best, attempted
            if index == len(self.loads):
                best_energy, best = energy, prefix
                return
            for profile in self.choices(self.loads[index], clocks):
                total = energy + profile.schedule.energy
                if total >= best_energy - TOL:
                    continue
                attempted += 1
                check = self.check(profile, current)
                if check.safe:
                    row = (index, self.loads[index], profile, check)
                    visit(index+1, profile.schedule.choice.clocks, check.end, total, [*prefix, row])

        visit(0, previous, state, 0., [])
        return best, attempted


def event_record(base, records, domain, phase):
    initial_row = []
    for index, rate, profile, check in records:
        state0 = stage_node_fields(check.values[0], domain.net, "start_")
        end = stage_node_fields(check.end, domain.net, "end_")
        per_node = stage_node_fields(check.values.max(axis=0), domain.net, "peak_event_")
        sch = profile.schedule
        initial_row.append(base | dict(phase=phase, window=index, b_rate=rate,
                                       verified=check.safe, proven_over_limit=check.above, energy_j=sch.energy,
                                       bound_c=check.upper, checked_hotspot_c=check.sample,
                                       peak_module_w=max(sch.total_w), jobs=len(sch.tasks),
                                       n_power_events=len(sch.total_w), switches=sch.switches,
                                       min_deadline_slack_s=sch.margin_s)
                           | sch.choice.fields() | state0 | end | per_node)
    return initial_row


def run_events(all_data):
    menu = {rate: build_menu(all_data[rate], rate) for rate in LOADS}
    menu_rows = []
    for rate, choices in menu.items():
        for tag, q in choices:
            sch = timetable(rate, q, q.clocks)
            menu_rows.append(dict(b_rate=rate, entry_rule=tag, energy_j=sch.energy,
                                  min_deadline_slack_s=sch.margin_s, **q.fields()))
    outcomes, windows, trace, tasks = [], [], [], []
    for model, (ambient, resistance) in product(EVENT["models"], PROTOCOL["representative_ambient_rpa"]):
        domain = EventDomain(network(model, resistance), ambient, menu)
        for history in EVENT["histories"]:
            state, clocks, status, prior, seconds = domain.initial(history)
            identity = dict(model=model, ambient_c=ambient, rpa_k_per_w=resistance, history=history)
            common = identity | dict(prior_status=status, prior_heavy_windows=seconds,
                                     initial_hotspot_c=max(state[:3]))
            windows.extend(event_record(identity | {"policy": "prior"}, prior, domain, "history"))
            if status == "certified":
                _, baseline_choice = domain.minimum_energy(clocks)
                baseline = domain.replay(baseline_choice, state)
                greedy = domain.greedy(clocks, state)
                joint, tries = domain.joint(clocks, state, baseline_choice)
                if len(greedy) == len(domain.loads):
                    assert len(joint) == len(domain.loads)
                    assert sum(r[2].schedule.energy for r in joint) <= sum(r[2].schedule.energy for r in greedy) + TOL
                if len(joint) == len(domain.loads):
                    assert sum(r[2].schedule.energy for r in joint) >= sum(r[2].schedule.energy for r in baseline) - TOL
            else:
                baseline, greedy, joint, tries = [], [], [], 0
            for policy, records in (("energy_only_joint", baseline), ("thermal_greedy", greedy), ("thermal_joint", joint)):
                base = identity | {"policy": policy}
                full = len(records) == len(domain.loads)
                certified = full and all(check.safe for _, _, _, check in records)
                paths = "|".join(f"{p.schedule.choice.gpu:g}/{p.schedule.choice.dla:g}/"
                                 f"{p.schedule.choice.a_dla}/{p.schedule.choice.b_dla}"
                                 for _, _, p, _ in records)
                outcomes.append(common | dict(policy=policy, complete=full, certified=certified,
                                               n_completed_windows=len(records), path=paths,
                                               total_energy_j=sum(p.schedule.energy for _, _, p, _ in records) if full else None,
                                               final_hotspot_c=max(records[-1][3].end[:3]) if records else None,
                                               max_bound_c=max(r[3].upper for r in records) if records else None,
                                               max_checked_c=max(r[3].sample for r in records) if records else None,
                                               n_attempted_edges=tries if policy == "thermal_joint" else None))
                windows.extend(event_record(base, records, domain, "decision"))
                if model == "tdg_equal" and ambient == 45 and resistance == .85 and history in ("cold", "light_plus_heavy_60s"):
                    for index, rate, profile, evaluation in records:
                        sch = profile.schedule
                        for i, (t, values) in enumerate(zip(sch.power_times, evaluation.values)):
                            trace.append(base | dict(window=index, b_rate=rate, time_s=index+t,
                                                     segment_w=sch.total_w[i] if i < len(sch.total_w) else None)
                                         | stage_node_fields(values, domain.net))
                        tasks.extend(base | dict(window=index, b_rate=rate, **task) for task in sch.tasks)
    return menu_rows, outcomes, windows, trace, tasks

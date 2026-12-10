"""Independent candidate generation on the frozen X1 request/action space."""
from itertools import combinations
import heapq
from time import perf_counter

import numpy as np
from scipy.linalg import expm
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix


DEVICE = np.r_[np.zeros(8, int), np.ones(4, int)]
TICKS_PER_SECOND = 10_000
SWITCH_TICKS = 5
POST_TICKS = 2


class BudgetExceeded(RuntimeError):
    pass


def guard(deadline):
    if perf_counter() >= deadline:
        raise BudgetExceeded("search wall-clock limit")


def electrical(px, temperature, plant):
    idle = px.idle + plant.beta * px.ib * temperature[1 + DEVICE]
    activity = px.act + plant.beta * (px.bs - px.ib) * temperature[1 + DEVICE]
    energy = (activity + idle - idle[[0, 8]][DEVICE]) * px.dur / TICKS_PER_SECOND
    return idle, activity, energy


class Constraints:
    def __init__(self, width):
        self.width = width
        self.row = []
        self.column = []
        self.value = []
        self.lower = []
        self.upper = []

    def add(self, coefficients, lower=-np.inf, upper=np.inf):
        for i, a in coefficients:
            if a:
                self.row.append(len(self.lower))
                self.column.append(i)
                self.value.append(a)
        self.lower.append(lower)
        self.upper.append(upper)

    def build(self):
        matrix = coo_matrix(
            (self.value, (self.row, self.column)), shape=(len(self.lower), self.width)
        ).tocsc()
        return LinearConstraint(matrix, self.lower, self.upper)


def fit_block(jobs, durations, energy, available, clocks, previous_post, heat, deadline, pace_w=0.):
    """MILP for alternative task transitions, one token per accelerator and CPU post."""
    n = len(jobs)
    pairs = list(combinations(range(n), 2))
    # Omit old CPU intervals that cannot intersect any feasible completion here.
    old_pairs = [
        (i, int(old)) for i, j in enumerate(jobs) for old in previous_post
        if j[4] + durations[j[1]].min() < old + POST_TICKS and j[2] - POST_TICKS > old - POST_TICKS
    ]
    starts, finishes = np.arange(n) + 12 * n, np.arange(n) + 13 * n
    size = 14 * n + 2 * len(pairs) + len(old_pairs)
    lower = np.zeros(size)
    upper = np.ones(size)
    # Dates are relative to the block's first release. Previous post may be negative.
    upper[starts] = jobs[:, 2] - POST_TICKS
    upper[finishes] = jobs[:, 2] - POST_TICKS
    lower[starts] = jobs[:, 4]
    upper[:12 * n] = (durations[jobs[:, 1]] <= (upper[finishes] - lower[starts])[:, None]).ravel()
    if np.any(upper[starts] < lower[starts]) or not upper[:12*n].reshape(n, 12).any(axis=1).all():
        return None, False, "no_eligible_action"
    m = int(max(upper[finishes].max(), available.max(), max(previous_post, default=0))) + 16
    rows = Constraints(size)
    action = np.arange(12 * n).reshape(n, 12)
    obj = np.zeros(size)
    obj[:12*n] = energy[jobs[:, 1]].ravel()
    # Keep near-equal energy solutions early for the next planning block.
    obj[finishes] = pace_w / TICKS_PER_SECOND + 1e-4 * float(energy.mean()) / max(1, m)
    for i, j in enumerate(jobs):
        rows.add([(x, 1) for x in action[i]], 1, 1)
        rows.add([(finishes[i], 1), (starts[i], -1)] +
                 [(x, -v) for x, v in zip(action[i], durations[j[1]])], 0, 0)
        ready = np.maximum(j[4], available[DEVICE] + SWITCH_TICKS * (np.arange(12) != clocks[DEVICE]))
        rows.add([(starts[i], 1)] + [(x, -v) for x, v in zip(action[i], ready)], 0)
    for p, (i, j) in enumerate(pairs):
        order, diff = 14 * n + 2 * p, 14 * n + 2 * p + 1
        rows.add([(finishes[j], 1), (finishes[i], -1), (order, -m)], POST_TICKS - m)
        rows.add([(finishes[i], 1), (finishes[j], -1), (order, m)], POST_TICKS)
        mode_diff = list(zip(action[i], range(12))) + list(zip(action[j], -np.arange(12)))
        rows.add(mode_diff + [(diff, -11)], upper=0)
        rows.add([(v, -a) for v, a in mode_diff] + [(diff, -11)], upper=0)
        for u in range(2):
            same = [(v, -m) for v in np.r_[action[i, DEVICE == u], action[j, DEVICE == u]]]
            rows.add([(starts[j], 1), (finishes[i], -1), (diff, -SWITCH_TICKS), (order, -m)] + same, -3*m)
            rows.add([(starts[i], 1), (finishes[j], -1), (diff, -SWITCH_TICKS), (order, m)] + same, -2*m)
    for p, (i, old) in enumerate(old_pairs):
        order = 14*n + 2*len(pairs) + p
        rows.add([(finishes[i], 1), (order, -m)], old + POST_TICKS - m, old - POST_TICKS)
    if heat is not None:
        weights, remaining = heat
        for weights_at_node, cap in zip(weights, remaining):
            rows.add(list(zip(action.ravel(), weights_at_node.ravel())), upper=cap)
    guard(deadline)
    result = milp(
        obj, integrality=np.ones(size), bounds=Bounds(lower, upper), constraints=rows.build(),
        options={"time_limit": min(2.0, max(.001, deadline - perf_counter())), "mip_rel_gap": .002},
    )
    if result.x is None:
        return None, False, "subproblem_time_limit" if result.status == 1 else "milp_no_incumbent"
    v = np.rint(result.x).astype(np.int64)
    selected = v[:12*n].reshape(n, 12)
    if not np.all(selected.sum(axis=1) == 1):
        raise RuntimeError("MILP incumbent has invalid mode assignment")
    return np.column_stack((selected.argmax(axis=1), v[starts], v[finishes])), result.status == 0, None


class AverageHeat:
    """A linear candidate screen, driven by the same X1 RC matrices and heat input."""
    def __init__(self, plant, px, initial, limit):
        self.state = initial.copy()
        self.room = limit - 35
        self.observed = px.obs
        self.cache = {}
        idle, _, _ = electrical(px, initial, plant)
        self.base = np.array([.6, idle[0], idle[8], .3, .85, 0., 0., 0.]) + plant.ambient
        self.dynamics = (-plant.K + np.diag(plant.beta * np.array([.004, px.ib[0], px.ib[8], 0., 0., 0., 0., 0.]))) / plant.C[:, None]
        self.capacities = plant.C

    def prepare(self, jobs, span, energy):
        if span not in self.cache:
            advance = expm(self.dynamics * span / TICKS_PER_SECOND)
            response = np.linalg.solve(self.dynamics, advance - np.eye(8)) / self.capacities
            self.cache[span] = advance, response
        advance, response = self.cache[span]
        term = advance @ self.state + response @ self.base
        power = energy[jobs[:, 1]] * TICKS_PER_SECOND / span
        response = response[:, 1 + DEVICE]
        weights = response[:, None, :] * power[None, :, :]
        return term, weights


def cauws(jobs, horizon, entry, plant, px, initial, limit, setting, deadline, stats):
    """Timed-token MILP in short static subproblems, with boundary state carried."""
    width, pace_w = setting
    free, clocks = np.zeros(2, int), entry.copy()
    post_ends = []
    plan = np.empty((len(jobs), 3), np.int64)
    heat = AverageHeat(plant, px, initial, limit)
    _, _, energy = electrical(px, initial, plant)
    cache = {}
    for lo in range(0, len(jobs), width):
        guard(deadline)
        hi = min(lo + width, len(jobs))
        start = jobs[lo, 0]
        stop = jobs[hi, 0] if hi < len(jobs) else horizon
        j = jobs[lo:hi].copy()
        j[:, [0, 2, 3, 4]] -= start
        past = tuple(sorted(t - start for t in post_ends if t + POST_TICKS > start))
        free_relative = np.maximum(free - start, -SWITCH_TICKS)
        key = (j.tobytes(), tuple(free_relative), tuple(clocks), past)
        term, weights = heat.prepare(j, max(1, stop-start), energy)
        obs = heat.observed
        cap = heat.room - term[obs]
        bound = (weights[obs], cap)
        if key in cache:
            candidate = cache[key]
            stats["model_reuse"] += 1
        else:
            stats["solver_calls"] += 1
            candidate, optimal, reason = fit_block(j, px.dur, energy, free_relative, clocks, past, None, deadline, pace_w)
            if candidate is None:
                return None, f"{reason}:request_{lo}"
            if optimal:
                cache[key] = candidate
        choice = candidate[:, 0]
        if (weights[obs][:, np.arange(len(j)), choice].sum(axis=1) > cap + 1e-8).any():
            stats["solver_calls"] += 1
            stats["thermal_resolves"] += 1
            candidate, _, reason = fit_block(j, px.dur, energy, free_relative, clocks, past, bound, deadline, pace_w)
            if candidate is None:
                return None, f"heat_{reason}:request_{lo}"
            choice = candidate[:, 0]
        heat.state = term + weights[:, np.arange(len(j)), choice].sum(axis=1)
        block = candidate.copy()
        block[:, 1:] += start
        plan[lo:hi] = block
        post_ends = [t + start for t in past] + list(block[:, 2])
        for u in range(2):
            rows = block[DEVICE[block[:, 0]] == u]
            if len(rows):
                f, _, finish = rows[np.argmax(rows[:, 2])]
                free[u], clocks[u] = finish, f
    return plan, None


def context_cap(plant, px, initial, limit):
    idle, activity, energy = electrical(px, initial, plant)
    base = np.array([.6, 0., 0., .3, .85, 0., 0., 0.]) + plant.ambient
    resistance = np.linalg.inv(plant.K)[px.obs]
    room = limit - 35 - resistance @ base
    # Conservative steady-state TSP surrogate, from Eq. (4) with X1 nodes instead of areas.
    peaks = idle[None, :] + activity
    return idle, peaks, energy, resistance[:, 1:3], room


class ThermalCursor:
    """Propagate only committed actions up to each new arrival using X1's event kernel."""
    def __init__(self, jobs, entry, plant, px, initial):
        self.jobs, self.plant, self.px = jobs, plant, px
        self.state = initial.copy()
        self.tick = 0
        self.mode = entry.copy()
        self.power = np.array([.6, px.idle[entry[0]], px.idle[entry[1]], .3, .85, 0., 0., 0.])
        self.slope = np.array([.004, px.ib[entry[0]], px.ib[entry[1]], 0., 0., 0., 0., 0.])
        self.events = []
        for j in jobs:
            self.pulse(j[3], j[4], 0, 1.3)
        assumed_slope = np.diag(self.slope * plant.beta)
        self.A = (-plant.K + assumed_slope) / plant.C[:, None]
        self.response = {}

    def event(self, tick, u, p, b=0.):
        if tick < self.tick:
            raise RuntimeError("A committed event would change the thermal past")
        heapq.heappush(self.events, (int(tick), int(u), float(p), float(b)))

    def pulse(self, s, e, u, p, b=0.):
        self.event(s, u, p, b)
        self.event(e, u, -p, -b)

    def commit(self, row):
        i, f, s, e = row
        px = self.px
        u = DEVICE[f]
        before = self.mode[u]
        kind = self.jobs[i, 1]
        if before != f:
            self.pulse(s-SWITCH_TICKS, s, u+1, .75)
            self.event(s, u+1, px.idle[f]-px.idle[before], px.ib[f]-px.ib[before])
            self.mode[u] = f
        self.pulse(s, e, u+1, px.act[kind, f], px.bs[kind, f]-px.ib[f])
        self.pulse(e, e+POST_TICKS, 0, .85)

    def advance(self, now):
        while self.events and self.events[0][0] <= now:
            tick, u, p, b = heapq.heappop(self.events)
            self.step(tick)
            self.power[u] += p
            self.slope[u] += b
        self.step(now)

    def step(self, tick):
        if tick > self.tick:
            matrix, *_ = self.plant.mat(
                self.plant.v[0], tuple(np.round(self.power, 12)),
                tuple(np.round(self.slope, 12)), tick-self.tick,
            )
            self.state = matrix[:8, :8] @ self.state + matrix[:8, 8]
            self.tick = tick

    def budget(self, model, horizon, limit):
        idle, peaks, energy, _, _ = model
        px, plant = self.px, self.plant
        idle, activity, energy = electrical(px, self.state, plant)
        span = max(1, horizon-self.tick)
        if span not in self.response:
            transition = expm(self.A * span / TICKS_PER_SECOND)
            integral = np.linalg.solve(self.A, transition-np.eye(8)) / plant.C
            self.response[span] = transition, integral
        transition, integral = self.response[span]
        fixed = np.array([.6, 0., 0., .3, .85, 0., 0., 0.]) + plant.ambient
        room = limit - 35 - (transition @ self.state + integral @ fixed)[px.obs]
        return idle, idle + activity, energy, integral[px.obs, 1:3], room


def insert(job, jobs, fixed, calendar, now, model, duration, stats, late, pace_w):
    """Find a nonpreemptive slot, starting with the lowest-energy eligible mode."""
    idle, peaks, energy, response, room = model
    kind = jobs[job, 1]
    ready = max(now, jobs[job, 4])
    due = jobs[job, 2] - POST_TICKS
    best = None
    for mode in np.argsort(energy[kind], kind="stable"):
        if best is not None and energy[kind, mode] >= best[0]:
            break
        u = DEVICE[mode]
        other = 1-u
        length = duration[kind, mode]
        if ready + length > due:
            continue
        device_rows = sorted((s, e, f) for _, f, s, e in calendar if DEVICE[f] == u)
        other_rows = sorted((s, e, i, f) for i, f, s, e in calendar if DEVICE[f] == other)
        past_end, past_mode = fixed[u]
        boundaries = device_rows + [(due + SWITCH_TICKS, due + SWITCH_TICKS, mode)]
        gaps = []
        for s, e, next_mode in boundaries:
            switch = SWITCH_TICKS * (past_mode != mode)
            lo = max(ready, now + switch, past_end + switch)
            hi = min(due-length, s-length-SWITCH_TICKS * (next_mode != mode))
            if hi >= lo:
                gaps.append((lo, hi))
            past_end, past_mode = e, next_mode
        blocked_post = {t+d for _, _, _, t in calendar for d in (-1, 0, 1)}
        baseline = response[:, u]*peaks[kind, mode]
        # Recompute allowable power at each context interval of the opposite device.
        time, idle_mode = now, fixed[other][1]
        heat_intervals = []
        for s, e, k, f in other_rows:
            if s > time:
                heat_intervals.append((time, s, idle[idle_mode]))
            heat_intervals.append((max(time, s), e, peaks[jobs[k, 1], f]))
            time, idle_mode = e, f
        if time < due:
            heat_intervals.append((time, due, idle[idle_mode]))
        blocked_heat = [(s, e) for s, e, power in heat_intervals
                        if not np.all(baseline + response[:, other]*power <= room + 1e-8)]
        for lo, hi in reversed(gaps) if late and not pace_w else gaps:
            starts = range(int(hi), int(lo)-1, -1) if late and not pace_w else range(int(lo), int(hi)+1)
            for start in starts:
                finish = start+length
                stats["placement_checks"] += 1
                if finish in blocked_post:
                    continue
                if not any(s < finish and e > start for s, e in blocked_heat):
                    row = (job, int(mode), int(start), int(finish))
                    if not pace_w:
                        return row
                    score = energy[kind, mode] + pace_w * (finish-ready) / TICKS_PER_SECOND
                    if best is None or score < best[0]:
                        best = score, row
                    break
            else:
                continue
            break
    return None if best is None else best[1]


def niknafs(jobs, horizon, entry, plant, px, initial, limit, setting, deadline, stats):
    """Arrival-triggered re-planning with a bounded perfect forecast and TSP screening."""
    steps, thermal, start_policy, pace_w = setting
    model = context_cap(plant, px, initial, limit)
    cursor = ThermalCursor(jobs, entry, plant, px, initial) if thermal == "transient" else None
    late = start_policy == "late"
    plan = np.full((len(jobs), 3), -1, np.int64)
    tentative = {}
    fixed = [(0, int(entry[0])), (0, int(entry[1]))]
    active = []
    for i, now in enumerate(jobs[:, 0]):
        guard(deadline)
        for k, row in sorted(tentative.items(), key=lambda item: item[1][2]):
            if k < i and row[2] - SWITCH_TICKS < now:
                _, mode, start, end = row
                if cursor is not None:
                    cursor.commit(row)
                plan[k] = mode, start, end
                active.append(row)
                u = DEVICE[mode]
                if fixed[u][0] < end:
                    fixed[u] = end, mode
                del tentative[k]
        active = [row for row in active if row[3] + POST_TICKS > now]
        required = sorted({k for k in tentative if k <= i} | {i})
        future = list(range(i+1, min(len(jobs), i+steps+1)))
        previous = list(tentative.values())
        if cursor is not None:
            cursor.advance(now)
            physical = cursor.budget(model, max(jobs[k, 2] for k in required+future), limit)
        else:
            physical = model

        def priority(k):
            slack = jobs[k, 2] - POST_TICKS - max(jobs[k, 4], now)
            can_fit = px.dur[jobs[k, 1]] <= slack
            scarce = not (can_fit[:8].any() and can_fit[8:].any())
            return (not scarce, jobs[k, 2], k)

        success = None
        # Predicted requests may be omitted from the forecast, never from final service.
        for queued in (required + future, required):
            stats["window_attempts"] += 1
            rows = []
            for k in sorted(queued, key=priority):
                # Running work appears here for opposite-device heat and CPU post only.
                candidate = insert(k, jobs, fixed, active + rows, now, physical, px.dur, stats, late, pace_w)
                if candidate is None:
                    break
                rows.append(candidate)
            else:
                success = rows
                break
        if success is None:
            retained = [r for r in previous if r[0] != i and r[0] <= i]
            existing = next((r for r in previous if r[0] == i), None)
            if existing is not None:
                success = retained + [existing]
            else:
                candidate = insert(i, jobs, fixed, active + retained, now, physical, px.dur, stats, late, pace_w)
                if candidate is None:
                    return None, f"request_not_admitted:{i}"
                success = retained + [candidate]
        tentative = {row[0]: row for row in success}
    for k, mode, start, end in tentative.values():
        plan[k] = mode, start, end
    if (plan < 0).any() or np.max(plan[:, 2]) + POST_TICKS > horizon:
        raise RuntimeError("non-complete regional schedule")
    return plan, None

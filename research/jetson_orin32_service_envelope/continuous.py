"""Registered constant and mixed-flow diagnostics, with inherited event certificates."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json

import numpy as np

from envelope import (B_RATES, CASES, FROZEN, HERE, OUT, CapacityModel, choices, write_json, EPS)
from evidence import (Action, LIMIT, Physical, Replay, csv_rows, period, save, snapshot, stream)
from model import timed_stream


def make_action(x):
    return Action(float(x[0]), float(x[1]), int(x[2]), int(x[3]))


def candidates(model, rates, key):
    grid = model.grid(*rates)
    ids, energy, temp, margin, posterior = choices(grid, key[1], CASES[key])
    pool = {}

    def add(name, mask, order):
        allowed = np.flatnonzero(mask)
        if len(allowed):
            i = allowed[np.lexsort(tuple(x[allowed] for x in reversed(order)))[0]]
            action = make_action(grid.quota[ids[i]])
            pool.setdefault(action, []).append(name)

    all_rows = np.ones(len(ids), dtype=bool)
    utilization = grid.utilization[ids].max(axis=1)
    add("minimum_energy", all_rows, (energy, margin))
    add("thermal_margin", all_rows, (margin, energy))
    add("minimum_safe_energy", margin <= EPS, (energy, margin))
    add("minimum_99_energy", posterior, (energy, margin))
    add("minimum_bottleneck", all_rows, (utilization, energy, margin))
    add("balanced_accelerators", all_rows, (abs(temp[:, 1] - temp[:, 2]), energy, margin))
    return pool, grid, ids, energy


def registered_points(key, config):
    points = defaultdict(set)
    for row in config["continuous_loads"]:
        if row["mode"] == key[0]:
            points[row["a"], row["b"]].add(row["reason"])
    for row in config["transitions"]:
        if row["mode"] == key[0]:
            for a, b, _ in row["phases"]:
                points[a, b].add("transition_endpoint")
    envelope = [r for r in csv_rows(OUT / "steady.csv") if (r["mode"], r["rpa"]) == key]
    for a in sorted({int(r["a"]) for r in envelope}):
        valid = [r for r in envelope if int(r["a"]) == a]
        last_safe = max(int(r["b"]) for r in valid if int(r["safe_quotas"]) > 0)
        conflict = [int(r["b"]) for r in valid if r["category"] == "B"]
        edges = [(last_safe, "steady_safe_edge")]
        if conflict:
            edges.extend([(min(conflict), "steady_conflict_edge"), (max(conflict), "steady_conflict_edge")])
        for edge, reason in edges:
            for b in (edge - 1, edge, edge + 1):
                if b in B_RATES:
                    points[a, b].add(reason)
    return dict(sorted(points.items()))


def history_from_registration(key, config, model, capacity):
    rates = {(r["a"], r["b"]) for r in config["continuous_loads"] if r["mode"] == key[0] and
             r["reason"] in ("capacity_fraction_0.65", "capacity_fraction_0.85", "capacity_fraction_0.95", "capacity_fraction_1")}
    eligible = []
    for rate in sorted(rates):
        menu = candidates(capacity, rate, key)[0]
        for action in menu:
            result = period(model, rate, action)
            if result["period_status"] == "safe":
                pressure = max((result["period_hot_hi"] - 50) / 47, (result["period_ttp_hi"] - 50) / 30)
                eligible.append((-pressure, rate, action))
    for _, rate, action in sorted(eligible):
        result = period(model, rate, action, startup=True)
        if "temperature" in result:
            return result | dict(history_source="highest_certified_pressure_in_registered_menu")
    prior = json.loads((FROZEN / "results/history_state.json").read_text(encoding="utf8"))[f"nominal_{key[0]}_{key[1]}"]
    result = period(model, (40, 60), Action(**prior["action"]), startup=True)
    assert "temperature" in result
    return result | dict(history_source="independently_recertified_A40_B60")


def trace_rows(key, flow, entry, label, replay, trace):
    (left, right, _), temperatures = trace
    seconds = np.r_[left[0], right] - replay.offset
    sample = np.searchsorted(seconds, np.linspace(seconds[0], seconds[-1], 181))
    peak = np.argmax(temperatures, axis=0)
    for i in np.unique(np.r_[sample, peak]):
        yield dict(mode=key[0], rpa=key[1], flow=flow, entry=entry, plan=label, time_s=seconds[i],
            **dict(zip(("cpu_c", "gpu_c", "dla_c", "internal_c", "ttp_c", "sink_c"), temperatures[i])))


def static_key(row):
    return row["admissible_order"], row["action"]


def finite_key(row):
    return row.get("energy_j", np.inf), row["action"]


def constant(key, rates, reasons, model, capacity, history):
    pool, grid, ids, energy = candidates(capacity, rates, key)
    allowed = {make_action(grid.quota[i]): float(e) for i, e in zip(ids, energy)}
    order = {a: i for i, a in enumerate(sorted(allowed, key=lambda a: (allowed[a], a)))}
    full = key == ("mode40", "1") and rates == (40, 73)
    selected = allowed if full else pool
    cases = dict(mode=key[0], rpa=key[1], a=rates[0], b=rates[1])
    a_rate, b_rate = rates
    rp = {"idle": Replay(model, ((a_rate, b_rate, 16),)),
          "warm": Replay(model, ((a_rate, b_rate, 16),), history)}
    rows, periods, certificate, traces = [], [], [], []
    for action in selected:
        constant_actions = (action,) * 16
        for entry, problem in rp.items():
            s = problem.make(constant_actions)
            if entry == "idle":
                periods.append(cases | dict(action=action.text, avg_w=allowed[action],
                    **period(model, rates, action, replay=(problem, s))))
            result, _ = problem.check(s)
            rows.append(cases | dict(entry=entry, action=action.text, avg_w=allowed[action],
                roles="|".join(pool.get(action, ())), admissible_order=order[action], **result))
    actions = {a.text: a for a in selected}
    by_period = {r["action"]: r for r in periods}
    summaries = []
    by_entry = {entry: [r for r in rows if r["entry"] == entry] for entry in rp}
    common_safe = {entry: {r["action"] for r in result if r["status"] == "safe"} for entry, result in by_entry.items()}
    for entry, problem in rp.items():
        result = by_entry[entry]
        status = Counter(r["status"] for r in result)
        best = min((r for r in result if "minimum_energy" in r["roles"].split("|")), key=static_key, default=None)
        best_scheduled = min((r for r in result if r["status"] not in ("deadline", "power")), key=finite_key, default=None)
        safe = min((r for r in result if r["status"] == "safe"), key=finite_key, default=None)
        nominees = {}
        if best:
            nominees.setdefault(best["action"], []).append("steady_minimum")
        if best_scheduled:
            nominees.setdefault(best_scheduled["action"], []).append("finite_energy_minimum")
        if safe:
            nominees.setdefault(safe["action"], []).append("finite_safe_minimum")
        # Check the specific steady safe substitute even if its finite classification differs.
        if full:
            for action, roles in pool.items():
                if "minimum_safe_energy" in roles:
                    nominees.setdefault(action.text, []).append("steady_safe_minimum")
            lost = sorted(common_safe["idle"] - common_safe["warm"], key=lambda a: order[actions[a]])
            if lost:
                nominees.setdefault(lost[0], []).append("first_safety_loss_with_history")
        for label, roles in nominees.items():
            action = actions[label]
            keep = full
            result1, trace = problem.check(problem.make((action,) * 16), keep=keep, certify=True)
            certificate.append(cases | dict(entry=entry, action=label, witness="|".join(roles), **result1))
            if keep and trace:
                traces.extend(trace_rows(key, "A40_B73", entry, "+".join(roles), problem, trace))
        summaries.append(cases | dict(entry=entry, reasons="|".join(sorted(reasons)),
            scope="full_constant" if full else "representative_menu", admissible=len(ids), tried=len(result),
            deadline=status["deadline"], power=status["power"], safe=status["safe"], hot=status["hot"],
            unresolved=status["unresolved"], safe99=sum(row.get("posterior99") == "safe" for row in result),
            idle_safe_warm_lost=len(common_safe["idle"] - common_safe["warm"]),
            warm_safe_idle_lost=len(common_safe["warm"] - common_safe["idle"]),
            warm_same_ledger_heat_only_lost=sum(r["status"] == "hot" and r.get("same_ledger_idle_initial_only") == "safe" for r in result),
            steady_minimum=best["action"] if best else "", steady_minimum_status=best["status"] if best else "none",
            steady_minimum_period=by_period[best["action"]]["period_status"] if best else "none",
            finite_energy_minimum=best_scheduled["action"] if best_scheduled else "",
            finite_energy_minimum_status=best_scheduled["status"] if best_scheduled else "none",
            finite_safe_minimum=safe["action"] if safe else "", finite_safe_j=safe["energy_j"] if safe else "",
            period_safe=sum(r["period_status"] == "safe" for r in periods),
            period_hot=sum(r["period_status"] == "hot" for r in periods),
            period_unresolved=sum(r["period_status"] == "unresolved" for r in periods),
            period_no_recurrence=sum(r["period_status"] == "no_recurrence" for r in periods)))
    return summaries, rows, periods, certificate, traces


def prefix(problem, actions, menus, thermal):
    # The frozen greedy/ordinary ranking keeps one prior prefix. The menus are
    # frozen constant-quota representatives, without a formal sampler or DP.
    for j, menu in enumerate(menus):
        candidates = []
        last = j == len(menus) - 1
        cut = j + 1 + (problem.tail if last else 0.)
        for action in menu:
            recipe = actions + (action,)
            schedule = problem.make(recipe)
            due = schedule.stream.deadline <= problem.offset + cut + EPS
            if np.any(schedule.end[due, 3] > schedule.stream.deadline[due] + EPS):
                continue
            L = problem.slice(schedule, j, cut)
            if L[2].sum(axis=1).max() > 40 + EPS:
                continue
            initial = problem.y0 if j == 0 else problem.thermal.run(problem.slice(schedule, 0, j), problem.y0)[0]
            _, _, high, energy, _ = problem.thermal.run(L, initial)
            risk = max(0., float(np.max(high - LIMIT))) if thermal else 0.
            candidates.append((risk, energy, recipe))
        if not candidates:
            return None, j + 1
        actions = min(candidates)[2]
    return actions, None


def transitions(key, row, model, capacity, history):
    phases = tuple(tuple(p) for p in row["phases"])
    stage_menus = [tuple(candidates(capacity, (a, b), key)[0]) for a, b, _ in phases]
    menus = tuple(menu for menu, (_, _, seconds) in zip(stage_menus, phases) for _ in range(seconds))
    cases = dict(mode=key[0], rpa=key[1], flow=row["flow"],
                 phase1=f"{phases[0][0]}/{phases[0][1]}", phase2=f"{phases[1][0]}/{phases[1][1]}")
    records, tested, traces, seams = [], [], [], []
    for entry, h in (("idle", None), ("warm", history)):
        problem = Replay(model, phases, h)
        choices_ = {}
        for policy in ("ordinary", "greedy"):
            choices_[policy] = prefix(problem, (), menus, policy == "greedy")
        safe, best_other = [], []
        for pair in product(*stage_menus):
            actions = tuple(a for a, p in zip(pair, phases) for _ in range(p[2]))
            result, _ = problem.check(problem.make(actions))
            item = (result.get("energy_j", np.inf), actions)
            if result["status"] == "safe":
                safe.append(item)
            elif result["status"] in ("hot", "unresolved"):
                best_other.append(item)
            tested.append(cases | dict(entry=entry, action1=pair[0].text, action2=pair[1].text, **result))
        choices_["phase_enumeration"] = (min(safe or best_other)[1], None) if safe or best_other else (None, None)
        for policy, (recipe, failed_window) in choices_.items():
            meta = cases | dict(entry=entry, policy=policy, segment_plans=int(np.prod([len(m) for m in stage_menus])),
                segment_safe_plans=len(safe))
            if recipe is None:
                records.append(meta | dict(status="no_prefix" if failed_window else "no_event_feasible_plan",
                                          failed_window=failed_window))
                continue
            s = problem.make(recipe)
            keep = key == ("mode40", "1")
            result, trace = problem.check(s, keep=keep, certify=True)
            rtext = "|".join(x.text for x in recipe)
            boundary = problem.offset + phases[0][2]
            carried = snapshot(s, boundary)
            seams.extend(meta | dict(phase_change_s=phases[0][2], request_stage="|".join(map(str, pending))) for pending in carried)
            records.append(meta | dict(recipe=rtext, phase_change_pending=len(carried), **result))
            if keep and trace:
                traces.extend(trace_rows(key, row["flow"], entry, policy, problem, trace))
    return records, tested, traces, seams


def check_frozen_streams(model):
    for phases in (((40, 60, 16),), ((40, 20, 8), (40, 60, 8)), ((40, 60, 8), (40, 20, 8))):
        frozen = timed_stream(tuple((b, d) for _, b, d in phases), (.3, .3), 1)
        generated = stream(phases)
        for name in ("release", "deadline", "kind", "ordinal", "cohort", "cut"):
            assert np.array_equal(getattr(frozen, name), getattr(generated, name)), (phases, name)
        p = Replay(model, phases)
        a = Action(*p.initial, 20, 5)
        s = p.make((a,) * 16)
        ratio = np.where(s.stream.kind == 0, a.a, a.b) / s.stream.load
        position = s.stream.ordinal * ratio
        expected = np.floor(position + ratio + 1e-12) > np.floor(position + 1e-12)
        assert np.array_equal(s.mapped, expected)


def one_platform(key, scratch):
    config = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
    physical = Physical(CASES[key])
    capacity = CapacityModel(CASES[key])
    check_frozen_streams(physical)
    history = history_from_registration(key, config, physical, capacity)
    directory = scratch / "_".join(key)
    write_json(directory / "history.json", history | {"action": history["action"].__dict__})
    print(key, "history", history["rates"], history["action"].text, round(history["period_hot_hi"], 4), flush=True)
    points = registered_points(key, config)
    const = [[], [], [], [], []]
    for rates, reasons in points.items():
        for x, y in zip(const, constant(key, rates, reasons, physical, capacity, history)):
            x.extend(y)
    for name, data in zip(("constant_summary", "constant_candidates", "period_candidates", "independent_constant", "constant_traces"), const):
        if data:
            save(directory, name, data, True)
    print(key, "constant", len(points), len(const[1]), flush=True)
    mixed = [[], [], [], []]
    for row in config["transitions"]:
        if row["mode"] == key[0]:
            for x, y in zip(mixed, transitions(key, row, physical, capacity, history)):
                x.extend(y)
    for name, data in zip(("transitions", "segment_plans", "transition_traces", "transition_seams"), mixed):
        if data:
            save(directory, name, data, True)
    print(key, "mixed", len(mixed[0]), flush=True)
    return directory


def run(workers, scratch):
    keys = tuple(CASES)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        folders = list(pool.map(one_platform, keys, [scratch] * len(keys)))
    histories = [dict(mode=key[0], rpa=key[1], **json.loads((f / "history.json").read_text(encoding="utf8")))
                 for key, f in zip(keys, folders)]
    write_json(OUT / "certified_histories.json", histories)
    for name in ("constant_summary", "constant_candidates", "period_candidates", "independent_constant",
                 "constant_traces", "transitions", "segment_plans", "transition_traces", "transition_seams"):
        rows = [r for f in folders if (f / (name + ".csv.gz")).exists() for r in csv_rows(f / (name + ".csv.gz"))]
        save(OUT, name, rows, name not in ("constant_summary", "transitions", "independent_constant"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--scratch", type=type(HERE), required=True)
    args = parser.parse_args()
    run(args.workers, args.scratch.resolve())

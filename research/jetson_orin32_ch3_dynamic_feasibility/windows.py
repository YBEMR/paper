"""Matched 1 s window search on the frozen continuous event engine."""

from collections import Counter
from dataclasses import dataclass
from hashlib import blake2b
import json
from time import perf_counter

import numpy as np

from catalog import encode, load_history, project
from evidence import Action, LIMIT, Replay, EPS
from thermal import cert

POLICIES = {"ordinary": (1, "none"), "greedy": (1, "current"), "multi_current": (4, "current"),
            "single_forecast": (1, "future"), "chapter3": (4, "future")}
BUDGET = 60.
RESERVE = 3.
PROOF_TOLERANCE = 1e-6


def digest(parent, action):
    return blake2b((parent + "_" + action.text).encode("ascii"), digest_size=9).hexdigest()


@dataclass
class Node:
    id: str
    seq: tuple
    mode: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    energy: float
    power: float
    drain: float
    current: float
    future: float
    forecast: float
    lower_margin: float


class WindowProblem:
    def __init__(self, row, platform, source, tier):
        self.row = row
        self.key = row["mode"], row["rpa"]
        self.phases = tuple(tuple(p) for p in row["phases"])
        self.history = load_history(self.key) if row["entry"] == "warm" else None
        self.replay = Replay(platform, self.phases, self.history)
        raw = {tuple(p[:2]): source["/".join(map(str, (*self.key, *p[:2])))][tier] for p in self.phases}
        self.menu = {rate: tuple(Action(*r["action"]) for r in records) for rate, records in raw.items()}
        self.heat = {rate: np.asarray([r["heat"] for r in records]) for rate, records in raw.items()}
        self.rates = tuple((a, b) for a, b, seconds in self.phases for _ in range(seconds))
        assert len(self.rates) == 16 and all(len(x) for x in self.menu.values())

    def initial(self):
        r = self.replay
        t = r.thermal.to_temp(r.y0)
        margin = float(max(t-LIMIT))
        return Node("root", (), r.y0, t, t, 0., 0., 0., margin, margin, margin, margin)

    def step(self, state, action, risk):
        r = self.replay
        start = len(state.seq)
        seq = (*state.seq, action)
        last = start + 1 == len(self.rates)
        end = start + 1 + (r.tail if last else 0.)
        plan = r.make(seq)
        due = plan.stream.deadline <= r.offset + end + EPS
        if np.any(plan.end[due, 3] > plan.stream.deadline[due] + EPS):
            return None, "deadline"
        L = r.slice(plan, start, end)
        watts = L[2].sum(1)
        power = float(watts.max())
        if power > 40 + EPS:
            return None, "power"
        if risk == "none":
            z, lo, hi, prediction = state.mode, state.lo, state.hi, state.forecast
            e = float((L[1]-L[0]) @ watts)
        else:
            z, lo, hi, e, _ = r.thermal.run(L, state.mode)
            prediction = float(max(hi-LIMIT))
            if risk in ("future", "oracle") and not last:
                # Advisory one-window risk under the known next load. Each row
                # uses the same RC network and a legal catalogue average.
                temps = project(r.thermal, self.heat[self.rates[start+1]], z, 1.)
                prediction = float((temps-LIMIT).max(1).min())
        low, high = np.maximum(lo,state.lo), np.maximum(hi,state.hi)
        node = Node(digest(state.id, action), seq, z, low, high, state.energy+e, max(power,state.power),
            float(max(0., plan.end[:,3].max()-(r.offset+start+1))), float(max(hi-LIMIT)),
            float(max(max(high-LIMIT), prediction)), prediction, float(max(low-LIMIT)))
        return node, "valid"

    def follow(self, seq, risk="future"):
        state = self.initial()
        for action in seq:
            state, status = self.step(state, action, risk)
            if state is None:
                return None, status
        return state, "valid"

    def certify(self, seq, independent=True, trace=False):
        plan = self.replay.make(seq)
        verdict, trajectory = self.replay.check(plan, keep=trace, certify=independent)
        return verdict, trajectory, plan


def risk_of(node, risk):
    return float(max(node.hi-LIMIT)) if risk == "current" else node.future


def select(pool, width, risk, diverse):
    if risk == "none":
        return sorted(pool, key=lambda n: (n.energy, n.seq))[:width]
    if risk == "oracle":
        return sorted(pool, key=lambda n: (n.future, n.current, n.energy, n.seq))[:width]
    order = sorted(pool, key=lambda n: (max(0., risk_of(n,risk)), n.energy, n.seq))
    if width == 1 or len(order) <= width:
        return order[:width]
    ranks = [dict(id=i, config=n.seq, energy=n.energy, drain=n.drain, risk=risk_of(n, risk))
             for i, n in enumerate(order)]
    return [order[x["id"]] for x in diverse(ranks, False)[:width]]


def proof_rejection(node):
    return node.lower_margin > PROOF_TOLERANCE


def commit_receipt(receipt, mode, start, seq, evidence):
    datum = dict(stage=mode, elapsed_before_write_s=perf_counter()-start,
                 recipe=[encode(action) for action in seq], evidence=evidence)
    with receipt.open("a", encoding="utf8", newline="\n") as handle:
        handle.write(json.dumps(datum, allow_nan=False) + "\n")
        handle.flush()
    return perf_counter() - start


def certify_terminals(p, terminals, risk, start, deadline, receipt):
    """Common energy-ranked full-horizon handoff with independent certificate."""
    counts = Counter()
    for node in sorted(terminals, key=lambda n: (n.energy, n.seq)):
        if perf_counter() >= deadline:
            counts["cert_timeout"] += 1
            break
        if risk != "none" and cert(node.lo,node.hi,node.power) == "hot":
            counts["proved_hot_terminal"] += 1
            continue
        data, _, _ = p.certify(node.seq, independent=False)
        counts["final_replay"] += 1
        if "energy_j" in data:
            assert abs(data["energy_j"] - node.energy) < 1e-7
        if data["status"] != "safe":
            counts["final_"+data["status"]] += 1
            continue
        data, _, _ = p.certify(node.seq)
        counts["independent_checks"] += 1
        if data["independent"] != "safe":
            counts["independent_not_safe"] += 1
            continue
        first = commit_receipt(receipt, "certified_first_and_best", start, node.seq, data)
        if start + first <= deadline:
            return node, data, first, counts
        counts["cert_timeout"] += 1
        break
    return None, {}, None, counts


def run_beam(p, policy, protocol, diverse, receipt, stage="mechanism", limit=None, trials_on=True):
    if policy == "oracle":
        width, risk = 32, "oracle"
    else:
        width, risk = POLICIES[policy]
    start = perf_counter()
    limit = BUDGET if limit is None else limit
    stop = start + limit
    prefix = [p.initial()]
    terminals = []
    best_observed = prefix[0]
    layers, trials = [], []
    tally = Counter()
    interrupted = False
    for layer, rate in enumerate(p.rates, 1):
        menu = p.menu[rate]
        if protocol == "equal_evaluations":
            proposals = [(prefix[(k+layer-1) % len(prefix)], a) for k,a in enumerate(menu)]
        else:
            proposals = [(state,a) for state in prefix for a in menu]
        offered = len(proposals)
        pool, attempts = [], []
        counts = Counter()
        for state, action in proposals:
            if perf_counter() >= stop - RESERVE:
                interrupted = True
                break
            node, disposition = p.step(state, action, risk)
            counts["evaluated"] += 1
            if risk == "future" and node is not None and layer < len(p.rates):
                counts["forecast_projection_rows"] += len(p.menu[p.rates[layer]])
            if risk == "oracle" and node is not None and proof_rejection(node):
                disposition = "proven_hot"
                node = None
            counts[disposition] += 1
            if node is not None:
                pool.append(node)
            if trials_on:
                attempts.append((state.id, action.text, node, disposition))
        tally.update(counts)
        last = layer == len(p.rates)
        kept = sorted(pool, key=lambda n: (n.energy, n.seq)) if last else select(pool,width,risk,diverse)
        if kept:
            best_observed = kept[0]
        ids = {n.id for n in kept}
        if trials_on:
            for parent, action, node, outcome in attempts:
                trials.append(dict(layer=layer, parent=parent, action=action, node=node.id if node else "",
                    result=("terminal" if last else "retained") if node and node.id in ids else
                           ("pruned" if node else outcome),
                    energy=round(node.energy,8) if node else "", current=round(node.current,7) if node and risk!="none" else "",
                    future=round(node.future,7) if node and risk in ("future","oracle") else ""))
        layers.append(dict(layer=layer, a=rate[0], b=rate[1], input_paths=len(prefix),
            generated_actions=len(menu), offered_pairs=offered, retained_paths=len(kept),
            pruned_paths=len(pool)-len(kept), paths="|".join(n.id for n in kept),
            **{k:counts[k] for k in ("evaluated","deadline","power","valid","proven_hot","forecast_projection_rows")}))
        if last:
            terminals = kept
            break
        if interrupted or not kept:
            break
        prefix = kept
    node, data, first, certificates = certify_terminals(p,terminals,risk,start,stop,receipt)
    result = dict(stage=stage, policy=policy, protocol=protocol, duration_budget_s=limit,
        evaluated=tally["evaluated"], forecast_projection_rows=tally["forecast_projection_rows"],
        deadline_rejects=tally["deadline"], power_rejects=tally["power"], hot_pruned=tally["proven_hot"],
        last_layer=len(layers), retained_width=width, menu_target_evaluations=sum(len(p.menu[r]) for r in p.rates),
        first_safe_s=first, total_s=perf_counter()-start, terminal_candidates=len(terminals),
        disposition="safe_witness" if node else "budget_exhausted" if interrupted or certificates["cert_timeout"]
                    else "heuristic_no_witness", recipe=[encode(a) for a in node.seq] if node else [],
        diagnostic_recipe=[encode(a) for a in best_observed.seq],
        **dict(certificates), **data)
    if node:
        assert first <= limit and result["status"] == "safe" and result["independent"] == "safe"
    return result, layers, trials


def exact_old_menu(p, receipt, time=20., cap=12000):
    """A safe witness or a sound bounded enumeration of the prior menu."""
    start = perf_counter()
    stop = start + time
    counts = Counter()
    stalled = False
    unresolved = False

    def visit(node):
        nonlocal stalled, unresolved
        layer = len(node.seq)
        if layer == len(p.rates):
            candidate, data, first, checks = certify_terminals(p, [node], "oracle", start, stop, receipt)
            counts.update(checks)
            if candidate:
                return candidate, data, first
            if not checks["proved_hot_terminal"] and not checks["final_hot"]:
                unresolved = True
            return None
        children = []
        for action in p.menu[p.rates[layer]]:
            if perf_counter() >= stop - RESERVE or counts["evaluated"] >= cap:
                stalled = True
                return None
            child, outcome = p.step(node, action, "oracle")
            counts["evaluated"] += 1
            counts["deepest"] = max(counts["deepest"], layer+1)
            if child is None:
                counts[outcome] += 1
            elif proof_rejection(child):
                counts["proven_hot"] += 1
            else:
                children.append(child)
        for child in sorted(children, key=lambda n:(n.future,n.current,n.energy,n.seq)):
            found = visit(child)
            if found or stalled:
                return found
        return None

    found = visit(p.initial())
    result = dict(stage="hard", policy="bounded_exact", protocol="old", time_limit_s=time, count_limit=cap,
                  total_s=perf_counter()-start, **dict(counts))
    if found:
        node, data, first = found
        return result | dict(disposition="safe_witness", recipe=[encode(a) for a in node.seq],
                             first_safe_s=first, **data)
    return result | dict(disposition="budget_exhausted" if stalled else "unresolved_terminals" if unresolved
                         else "proved_infeasible_in_specified_menu", recipe=[])

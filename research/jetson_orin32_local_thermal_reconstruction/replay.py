"""Replay inherited window actions under previously validated thermal models."""

import csv
from collections import Counter, defaultdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json

import numpy as np

from reconstruct import (HERE, OUT, REG, CASES, CapacityModel, Action, Replay,
                         candidates, physical, legal_history, save, simple_action, write_json)



DYNAMIC = HERE.parent / "jetson_orin32_ch3_dynamic_feasibility"
SERVICE = HERE.parent / "jetson_orin32_service_envelope"
service_spec = spec_from_file_location("service_thermal_menu", SERVICE / "continuous.py")
service_module = module_from_spec(service_spec)
service_spec.loader.exec_module(service_module)
frozen_menu = service_module.candidates
SELECTED = REG["event_models"]
POLICIES = {"ordinary", "greedy", "chapter3"}


def rows(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def decode(recipe):
    actions = []
    for row in recipe.split("|"):
        freq, quotas = row.split(":")
        g, d = map(float, freq.split("/"))
        a, b = map(int, quotas.split("/"))
        actions.append(Action(g, d, a, b))
    return tuple(actions)


def recipe_text(actions):
    return "|".join(x.text for x in actions)


def specs():
    prior = read(DYNAMIC / "REGISTRATION.json")
    for name, digest in prior["input_sha256"].items():
        raw = (SERVICE / name).read_bytes().replace(b"\r\n", b"\n")
        assert sha256(raw).hexdigest() == digest, name
    result = prior["finite"].copy()
    assert len(result) == 48
    for (mode, rpa), rate, entry in product(CASES, REG["fixed_controls_ab"], ("idle", "warm")):
        a, b = rate
        result.append(dict(id=f"{mode}_{rpa}_A{a}_B{b}_{entry}", mode=mode, rpa=rpa, entry=entry,
            flow=f"A{a}_B{b}", phases=[[a,b,16]], difficult=False))
    return result


def recipes():
    choices = defaultdict(lambda: defaultdict(set))
    for name in ("mechanism_results.csv", "hard_results.csv"):
        for row in rows(DYNAMIC / "results" / name):
            if name == "mechanism_results.csv" and (row["policy"] not in POLICIES
                    or row["protocol"] != "full_menu_per_prefix"):
                continue
            recipe = row["recipe"] or row.get("diagnostic_recipe")
            if not recipe:
                continue
            decoded = decode(recipe)
            assert len(decoded) == 16
            choices[row["id"]][decoded].add(row["policy"] + "/" + row.get("tier", ""))
    return choices


def make_histories(model_lookup, history_rows):
    previous, common, output = {}, {}, []
    for key, models in model_lookup.items():
        original = history_rows[key]
        primary = (tuple(original["rates"]), Action(**original["action"]), original["history_s"])
        relaxed = ((40,20), simple_action(*key, (40,20)), 400)
        for label, (rate, act, duration) in (("frozen_high_pressure", primary), ("common_low_pressure", relaxed)):
            histories = {}
            for variant, p in models.items():
                info = legal_history(p, rate, act, duration)
                ok = "temperature" in info
                output.append(dict(mode=key[0], rpa=key[1], model=variant, history=label,
                    rates=list(rate), action=act.text, legal=ok,
                    **{k:v for k,v in info.items() if k not in ("action","rates")}))
                if ok:
                    histories[variant] = info
                    assert info["history_s"] == duration
                    if variant == "frozen" and label == "frozen_high_pressure":
                        assert max(abs(np.array(info["temperature"]) - original["temperature"])) < 1e-10
                    if histories:
                        base = next(iter(histories.values()))
                        assert base["pending"] == info["pending"]
            if label == "frozen_high_pressure":
                previous[key] = histories
            else:
                assert len(histories) == len(models), key
                common[key] = histories
    return previous, common, output


def check_match(schedule, p, old, vec, old_bypass):
    for n in ("mapped", "ready", "start", "end", "lane", "watts"):
        assert np.array_equal(getattr(schedule, n), getattr(old, n)), n
    assert schedule.switches == old.switches
    assert np.array_equal(schedule.stream.release, old.stream.release)
    assert np.array_equal(schedule.stream.deadline, old.stream.deadline)
    ledger = Replay.slice(p, schedule, 0, p.horizon+p.tail)
    assert np.array_equal(ledger[0], vec[0]) and np.array_equal(ledger[1], vec[1])
    heat_shift = 11.4*(p.bypass-old_bypass)*np.array([0,0,0,-1,1,0])
    assert np.allclose(ledger[2]-vec[2], heat_shift, atol=1e-11, rtol=0)
    return float(np.max(abs(ledger[2].sum(axis=1)-vec[2].sum(axis=1))))



class ThermalReplay(Replay):
    """Subdivide constant-power intervals before the same two thermal certificates."""

    def __init__(self, p, phases, history, step):
        super().__init__(p, phases, history)
        self.step_s = step

    def slice(self, schedule, left, right):
        start, end, watts = super().slice(schedule, left, right)
        if self.step_s == 0.:
            return start, end, watts
        step = self.step_s
        first = round(start[0] / step)
        last = round(end[-1] / step)
        mesh = np.round(np.arange(first, last+1) * step, 11)
        mesh = mesh[(mesh > start[0]) & (mesh < end[-1])]
        ticks = np.unique(np.r_[start, end[-1], mesh])
        slots = np.searchsorted(start, ticks[:-1], side="right") - 1
        assert np.all(ticks[1:] <= end[slots]+1e-11)
        return ticks[:-1], ticks[1:], watts[slots]

def compare_case(spec, tag, models, menus, history):
    group = []
    base_checks = {}
    disagreements = 0
    peak_power_difference = 0.
    for name, p in models.items():
        if history is not None and name not in history:
            group.append(dict(id=spec["id"], mode=spec["mode"], rpa=spec["rpa"], entry=tag, model=name,
                              status="no_legal_registered_history", eligible_recipes=len(menus)))
            continue
        step = 0. if name == "frozen" else .002
        replay = ThermalReplay(p, tuple(tuple(x) for x in spec["phases"]),
                               None if history is None else history[name], step)
        results = []
        for number, (actions, roles) in enumerate(menus.items(), 1):
            schedule = replay.make(actions)
            if name == "frozen":
                base_checks[actions] = (schedule, replay.slice(schedule, 0, replay.horizon+replay.tail))
            else:
                prior, vec = base_checks[actions]
                err = check_match(schedule, replay, prior, vec, models["frozen"].bypass)
                peak_power_difference = max(peak_power_difference, err)
            outcome, _ = replay.check(schedule)
            data = dict(id=spec["id"], mode=spec["mode"], rpa=spec["rpa"], entry=tag, model=name,
                recipe_id=number, roles="|".join(sorted(roles)), difficult=spec["difficult"],
                recipe=recipe_text(actions), thermal_max_step_s=step) | outcome
            results.append((data, schedule))
        admissible = [(row,s) for row,s in results if row["status"] in ("safe", "hot", "unresolved")]
        safe = [(row,s) for row,s in admissible if row["status"] == "safe"]
        focus = {}
        for label, pool in (("minimum_energy", admissible), ("minimum_safe_energy", safe)):
            if pool:
                x, s = min(pool, key=lambda item: (item[0]["energy_j"], item[0]["recipe_id"]))
                focus.setdefault(x["recipe_id"], (x,s,[]))[2].append(label)
        for x,s,labels in focus.values():
            certificate, _ = replay.check(s, certify=True)
            if "unresolved" in (certificate["independent"], certificate["status"]) and step > 0.:
                replay.step_s = .0005
                certificate, _ = replay.check(s, certify=True)
                x["thermal_max_step_s"] = replay.step_s
                replay.step_s = step
            if certificate["independent"] != certificate["status"]:
                disagreements += 1
            x.update(certificate)
            x["certified_as"] = "|".join(labels)
        group.extend(x for x,s in results)
    return group, peak_power_difference, disagreements


def summarize(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["id"],r["entry"],r["model"]].append(r)
    summary = []
    for (_, _, model), items in groups.items():
        stats = Counter(r["status"] for r in items)
        anchor = items[0]
        info = {k:anchor[k] for k in ("id","entry","model","mode","rpa")}
        summary.append(info | dict(recipes=len(items) if "recipe_id" in anchor else anchor["eligible_recipes"],
            status_counts="|".join(f"{s}:{n}" for s,n in sorted(stats.items()))))
        for label in ("minimum_energy","minimum_safe_energy"):
            r = next((r for r in items if label in r.get("certified_as","").split("|")), None)
            if r is not None:
                summary[-1].update({f"{label}_{k}":r[k] for k in ("recipe_id","energy_j","status","hot_hi","ttp_hi",
                                                                 "power_w","minimum_inclusive_slack_s","independent")})
    return summary


def steady_diagnosis(model_lookup):
    output = []
    for (mode,rpa), models in model_lookup.items():
        nominal = CASES[mode,rpa]
        capacity = CapacityModel(nominal)
        rates = {tuple(x) for x in REG["fixed_controls_ab"]}
        rates.update(tuple(p[:2]) for s in read(DYNAMIC/"REGISTRATION.json")["finite"]
                     if s["mode"] == mode for p in s["phases"])
        for rate in sorted(rates):
            for name, p in models.items():
                grid = capacity.grid(*rate)
                ids = np.flatnonzero(grid.allowed)
                heat = grid.heat[ids].copy()
                heat[:,3] -= 11.4*p.bypass
                heat[:,4] += 11.4*p.bypass
                t = np.linalg.solve(p.net.g, heat.T).T + p.net.ambient
                energy = heat.sum(1)
                assert np.allclose(energy, grid.heat[ids].sum(1), atol=1e-11)
                assert np.allclose(t[:,4], p.net.ambient+float(rpa)*energy, atol=1e-11)
                hot = t[:,:3].max(1)
                margin = np.maximum(hot-97., t[:,4]-80.)
                safe = margin <= 1e-9
                rank = np.lexsort((np.arange(len(ids)), margin, energy))
                best = rank[0]
                alternative = next((i for i in rank if safe[i]), None)

                def describe(i, prefix):
                    if i is None:
                        return {}
                    g,d,a,b = grid.quota[ids[i]]
                    act = Action(g,d,int(a),int(b))
                    return {prefix+"_action":act.text,prefix+"_avg_w":energy[i],
                            prefix+"_hot_c":hot[i],prefix+"_ttp_c":t[i,4]}

                output.append(dict(mode=mode, rpa=rpa, model=name, a=rate[0], b=rate[1],
                    admissible=len(ids), safe97=int(safe.sum()),
                    safe99=int(((hot<=99+1e-9)&(t[:,4]<=80+1e-9)).sum()), lowest_energy_safe=bool(safe[best]),
                    **describe(best,"minimum_energy"), **describe(alternative,"minimum_safe_energy")))
    return output


def run():
    checked = read(OUT/"physical_validation.json")
    assert checked["models"] == len(CASES)*8
    model_lookup = {key:{m.name:physical(key,m) for m in candidates(key) if m.name in SELECTED}
                    for key in CASES}
    history_rows = {(r["mode"],r["rpa"]):r for r in read(SERVICE / "results/certified_histories.json")}
    previous, common, histories = make_histories(model_lookup, history_rows)
    write_json(OUT/"replay_histories.json", histories)
    all_specs = specs()
    preset = recipes()
    records = []
    power_error, disagreements, comparisons = 0., 0, 0
    for spec in all_specs:
        key = spec["mode"],spec["rpa"]
        models = model_lookup[key]
        chosen = preset[spec["id"]]
        if spec["flow"].startswith("A"):
            rate = tuple(spec["phases"][0][:2])
            menu, _, _, _ = frozen_menu(CapacityModel(CASES[key]), rate, key)
            chosen = {(a,)*16:roles for a,roles in menu.items()}
        assert chosen, spec
        histories = (("idle", None),) if spec["entry"] == "idle" else (("frozen_high_pressure", previous[key]),)
        if spec["entry"] == "warm" and len(previous[key]) != len(models):
            histories += (("common_low_pressure", common[key]),)
        for tag, history in histories:
            data, error, mismatches = compare_case(spec, tag, models, chosen, history)
            records.extend(data)
            power_error = max(power_error, error)
            disagreements += mismatches
            comparisons += 1
        print(spec["id"], len(chosen), flush=True)
    save("event_replay", records)
    summary = summarize(records)
    save("replay_summary", summary)
    steady = steady_diagnosis(model_lookup)
    save("steady_diagnosis", steady)
    assert disagreements == 0, disagreements
    write_json(OUT/"replay_validation.json", dict(inherited_conditions=len(all_specs), entry_conditions=comparisons,
        comparison_rows=len(records), model_condition_rows=len(summary), steady_conditions=len(steady),
        selected_independent_certificates=sum(bool(r.get("certified_as")) for r in records),
        independent_disagreements=disagreements, maximum_power_ledger_difference_w=power_error,
        statuses=dict(Counter(r["status"] for r in records))))
    print(len(records), "replayed condition-model-recipes")


if __name__ == "__main__":
    run()

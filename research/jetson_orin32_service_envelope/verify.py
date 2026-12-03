"""Cross-check frozen inputs, steady witnesses, and event evidence before archiving."""

from collections import Counter
import json
import math

from envelope import CASES, A_RATES, B_RATES, OUT, write_json
from evidence import Action, Physical, Replay, csv_rows, period, save
from thermal import independent


def cycle_witnesses(steady):
    result = []
    for mode, rpa in CASES:
        model = Physical(CASES[mode, rpa])
        for b in (72, 73, 74):
            row = steady[mode, rpa, 40, b]
            for role in ("energy", "safe", "margin"):
                if not row[role + "_gpu"]:
                    continue
                action = Action(float(row[role + "_gpu"]), float(row[role + "_dla"]),
                                int(row[role + "_a_dla"]), int(row[role + "_b_dla"]))
                p = Replay(model, ((40, b, 12),))
                schedule = p.make((action,) * 12)
                if (schedule.end[:, 3] > schedule.stream.deadline + 1e-9).any():
                    result.append(dict(mode=mode, rpa=rpa, a=40, b=b, role=role, action=action.text,
                                       status="deadline"))
                    continue
                primary = period(model, (40, b), action, replay=(p, schedule))
                if primary["period_status"] == "no_recurrence":
                    result.append(dict(mode=mode, rpa=rpa, a=40, b=b, role=role, action=action.text,
                                       status="no_recurrence"))
                    continue
                confirm = independent(schedule, model.thermal, 4., 6., True)
                assert {primary["period_status"], confirm["status"]} != {"hot", "safe"}
                result.append(dict(mode=mode, rpa=rpa, a=40, b=b, role=role, action=action.text,
                                   **primary, **confirm))
    save(OUT, "independent_period_witnesses", result)
    return result


def run():
    rows = csv_rows(OUT / "steady.csv")
    steady = {(x["mode"], x["rpa"], int(x["a"]), int(x["b"])): x for x in rows}
    assert len(steady) == len(rows) == len(CASES) * len(A_RATES) * len(B_RATES)
    assert all(int(r["admissible"]) == sum(int(r[k]) for k in ("safe_quotas", "hotspot_only", "ttp_only",
               "both_thermal_limits")) for r in rows)
    opp = Counter()
    for r in csv_rows(OUT / "steady_by_opp.csv.gz"):
        for col in ("capacity_quotas", "admissible", "safe_quotas", "safe99_quotas"):
            key = r["mode"], r["rpa"], int(r["a"]), int(r["b"])
            opp[key, col] += int(r[col])
    assert all(opp[k, c] == int(steady[k][c]) for k, c in opp)
    example = steady["mode40", "1", 40, 73]
    assert (example["category"], example["admissible"], example["safe_quotas"]) == ("B", "1034", "23")
    assert tuple(float(example["energy_" + name]) for name in ("gpu", "dla", "a_dla", "b_dla")) == (816, 614.4, 32, 14)
    assert tuple(float(example["safe_" + name]) for name in ("gpu", "dla", "a_dla", "b_dla")) == (816, 1228.8, 40, 22)
    for field, expected in {"energy_avg_w":28.481333652, "energy_hot_c":97.739216292,
                            "safe_avg_w":28.665552922, "safe_hot_c":96.753406273}.items():
        assert math.isclose(float(example[field]), expected, abs_tol=1e-7)
    assert len(csv_rows(OUT / "frozen_regression.csv")) == 12
    finite = csv_rows(OUT / "constant_candidates.csv.gz")
    periods = csv_rows(OUT / "period_candidates.csv.gz")
    point_keys = ("mode", "rpa", "a", "b", "entry")
    summary = csv_rows(OUT / "constant_summary.csv")
    counts = Counter((tuple(row[k] for k in point_keys), row["status"]) for row in finite)
    for row in summary:
        key = tuple(row[k] for k in point_keys)
        assert int(row["tried"]) == sum(counts[key, s] for s in ("safe", "hot", "power", "deadline", "unresolved"))
        assert int(row["safe"]) == counts[key, "safe"]
    assert len([r for r in periods if (r["mode"], r["rpa"], r["a"], r["b"]) == ("mode40", "1", "40", "73")]) == 1034
    for entry in ("idle", "warm"):
        assert len([r for r in finite if tuple(r[k] for k in point_keys) == ("mode40", "1", "40", "73", entry)]) == 1034
    transitions = csv_rows(OUT / "transitions.csv")
    assert len(transitions) == len({tuple(r[k] for k in ("mode", "rpa", "flow", "entry", "policy")) for r in transitions}) == 144
    candidates = csv_rows(OUT / "segment_plans.csv.gz")
    for row in transitions:
        match = [r for r in candidates if all(r[k] == row[k] for k in ("mode", "rpa", "flow", "entry"))]
        assert len(match) == int(row["segment_plans"])
        assert sum(r["status"] == "safe" for r in match) == int(row["segment_safe_plans"])
    certificates = csv_rows(OUT / "independent_constant.csv") + transitions
    certified = [r for r in certificates if r.get("independent")]
    assert certified and all({r["independent"], r["status"]} != {"safe", "hot"} for r in certified)
    assert all(float(r["energy_error_j"]) < 1e-7 and float(r["midpoint_power_residual_w"]) < 1e-8 for r in certified)
    assert all(float(r["energy_conservation_error_j"]) < 1e-7 for r in certified)
    histories = json.loads((OUT / "certified_histories.json").read_text(encoding="utf8"))
    assert len(histories) == 4 and all(r["independent_startup"] == r["independent_period"] == "safe" for r in histories)
    for r in [*finite, *candidates, *transitions]:
        if r["status"] == "safe":
            assert float(r["hot_hi"]) <= 97 and float(r["ttp_hi"]) <= 80 and float(r["power_w"]) <= 40 + 1e-9
            assert int(r["deadline_misses"]) == int(r["inherited_deadline_misses"]) == 0
    cycles = cycle_witnesses(steady)
    validation = dict(steady_points=len(rows), constant_points=len(summary) // 2,
                          constant_event_cases=len(finite), period_cases=len(periods),
                          transition_cases=len(transitions), segment_candidates=len(candidates),
                          independent_finite=len(certified), independent_cycles=sum("energy_j" in r for r in cycles),
                          max_independent_energy_residual_j=max(float(r["energy_error_j"]) for r in certified),
                          max_ledger_midpoint_residual_w=max(float(r["midpoint_power_residual_w"]) for r in certified),
                          finite_disagreements=sum(r["independent"] != r["status"] for r in certified))
    write_json(OUT / "validation.json", validation)
    print(json.dumps(validation, indent=2))


if __name__ == "__main__":
    run()

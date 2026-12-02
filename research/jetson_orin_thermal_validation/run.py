"""Reproduce checks and all three experiments on frozen MVP inputs."""

import argparse
import json
from pathlib import Path
import time

import numpy as np
from scipy.linalg import expm

from event_study import EVENT, EventDomain, build_menu, run_events
from history import run_history
from steady_study import run_steady
from thermal import HERE, Dynamics, TOL, inherited_inputs, mvp, network, reference_checks, write_csv


def check_event_against_direct_exponential(all_data):
    """Cross-check event endpoints with an independent per-interval affine solve."""
    rate = 100
    data = all_data[rate]
    menu = {rate: build_menu(data, rate)}
    net = network("tdg_equal", 0.85)
    domain = EventDomain(net, 45, menu)
    first = menu[rate][0][1]
    profile = domain.profile(rate, first, first.clocks)
    initial = np.array([65, 68, 64, 63, 61, 59], dtype=float)
    state = initial.copy()
    result = domain.check(profile, state)
    differential = -net.g / net.c[:, None]
    inv = np.linalg.inv(net.g)
    maxi = max(state[:3])
    max_error = 0.
    mid_sample = maxi
    for i, (dt, source) in enumerate(zip(np.diff(profile.schedule.power_times), profile.source)):
        equilibrium = domain.ambient + source @ inv
        middle = equilibrium + expm(differential * (dt/2)) @ (state - equilibrium)
        state = equilibrium + expm(differential * dt) @ (state - equilibrium)
        mid_sample = max(mid_sample, max(middle[:3]))
        maxi = max(maxi, max(state[:3]))
        max_error = max(max_error, np.max(np.abs(state - result.values[i+1])))
    assert max_error < TOL and np.isclose(maxi, result.values[:, :3].max())
    assert mid_sample <= result.upper + TOL
    assert np.allclose(Dynamics.from_network(net).kernel(3000)[0], inv, atol=TOL)
    return dict(max_event_endpoint_error_c=max_error, independent_mid_event_hotspot_c=mid_sample,
                proven_upper_c=result.upper, checked_events=len(profile.source))


def go(output):
    output.mkdir(parents=True, exist_ok=True)
    timings = time.monotonic()
    checks = {"inherited": mvp.run_checks()}
    data = inherited_inputs()
    ref = reference_checks()
    write_csv(output, "reference", ref)
    print("reference", len(ref), flush=True)
    steady, front, cloud, cpu = run_steady(data)
    write_csv(output, "steady_grid", steady, compressed=True)
    write_csv(output, "pareto", front, compressed=True)
    write_csv(output, "plot_points", cloud, compressed=True)
    write_csv(output, "cpu_sensitivity", cpu)
    print("steady", len(steady), "pareto", len(front), flush=True)
    horizons, seq = run_history(data)
    write_csv(output, "horizon", horizons, compressed=True)
    write_csv(output, "sequence", seq, compressed=True)
    print("history", len(horizons), "trace points", len(seq), flush=True)
    checks["event_crosscheck"] = check_event_against_direct_exponential(data)
    menu, scores, windows, traces, tasks = run_events(data)
    write_csv(output, "event_menu", menu)
    write_csv(output, "event_policies", scores, compressed=True)
    write_csv(output, "event_windows", windows, compressed=True)
    write_csv(output, "event_trace", traces, compressed=True)
    write_csv(output, "event_tasks", tasks, compressed=True)
    checks["rows"] = dict(reference=len(ref), steady=len(steady), pareto=len(front), cloud=len(cloud),
                          cpu=len(cpu), horizon=len(horizons), sequence=len(seq), menu=len(menu),
                          event_policies=len(scores), event_windows=len(windows), event_traces=len(traces),
                          event_tasks=len(tasks))
    with (output / "checks.json").open("w", encoding="utf-8", newline="\n") as file:
        json.dump(checks, file, indent=2)
        file.write("\n")
    print(f"events {len(scores)}; total wall {time.monotonic() - timings:.1f} s", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    go(parser.parse_args().out)

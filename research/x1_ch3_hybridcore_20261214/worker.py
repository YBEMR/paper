"""Exactly one timed call per fresh interpreter. No warmups or extra solver calls."""
import sys
from pathlib import Path
import time
import contextlib
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hybrid import TAGS, environment, encoded, Observe, digest


def event_peak(env, result):
    """After timing, reconstruct the event endpoints without adaptive interior samples."""
    x, np = env["x"], env["np"]
    p = result["plan"]
    if p is None:
        return None
    assert x.schedule_hash(p) == result["winner"]
    tt, power, _, _ = x.cm.ledger(result["jobs"], p, result["H_ticks"], result["entry"])
    z = np.r_[result["initial_rise_K"], 1., 0.]
    peak = float(max(z[x.px.obs]))
    for dt, row in zip(np.diff(tt), power):
        matrix = x.cm.matrices(result["case"]["plant"], tuple(row[:8]), tuple(row[8:]), int(dt))[0]
        z = matrix @ z
        peak = max(peak, float(max(z[x.px.obs])))
    assert abs(z[9] - result["certificate"]["J"]) < 1e-6
    return 35 + peak


def run(env, arm, tag, index, out):
    algorithm = env["algorithm"]
    c = env["case"](tag)
    env["reset_menu"]()
    env["counts_used"].clear()
    obs = Observe()
    with env["globals_for_solve"]():
        with contextlib.ExitStack() as hooks:
            obs.install(env, hooks)
            start = time.perf_counter()
            it = algorithm.records([c])
            rec = next(it)
            seconds = time.perf_counter() - start
        v = algorithm.delivery(rec)
        st = v["search"] or {}
        checks = st.get("screen_attempts", st.get("attempts", 0))
        cert = v["certificate"] or {}
        certs = rec["certificates"]
        seed_ids = [e["id"] for e in st.get("events", []) if e["stage"] == "construct"]
        picks = st.get("seeds_for_joint", [])
        ref = env["fr"][tag]
        assert v["jobs_hash"] == ref["jobs_hash"]
        assert checks <= 384 and len(seed_ids) <= 20 and len(picks) <= 4 and len(certs) <= 24
        assert st.get("screened", 0) <= (20 if st.get("route") == "direct" else 128)
        source, trace = obs.export(checks)
        inputs = encoded(source)
        key = digest(inputs)
        datafile = out / "inputs" / (key + ".json")
        if not datafile.exists():
            datafile.write_bytes(inputs)
        assert datafile.read_bytes() == inputs
        row = dict(run=index, tag=tag, arm=arm, status=v["status"], winner=v["winner"],
                   jobs_hash=v["jobs_hash"], case=c, requests=len(v["jobs"]),
                   J=cert.get("J"), event_peak_C=event_peak(env, v), sample_peak_C=cert.get("peak"),
                   upper_C=cert.get("upper"), limit_C=float(ref["limit_C"]),
                   sec=seconds, stage_s=st.get("stage_s", {}), checks=checks,
                   profile=algorithm.OFFICIAL_RULE, seeds=seed_ids, picks=picks,
                   joint_results=st.get("joint_results", []), seed_best=st.get("seed_best"),
                   hot_recovery=st.get("hot_recovery", False), timeout=st.get("timeout", False),
                   safe_seeds=sum(bool(certs[i]["safe"]) for i in seed_ids),
                   certificates=certs, stats={k: val for k, val in st.items()
                       if k not in ("first_safe_clock","stage_s","seeds_for_joint","joint_results","events")},
                   origins=st.get("events", []), counts=dict(env["counts_used"]),
                   frozen=dict(J=ref["J"], status=ref["status"], winner=ref["winner"]),
                   route=source.get("route"), source=key, trace=trace)
        it.close()
    path = out / "raw" / (index + ".json")
    raw = encoded(row)
    with path.open("xb") as f:
        f.write(raw)
    print(index, tag, arm, row["status"], round(seconds,3), checks, row["route"],
          len(trace.get("replay", [])), row["hot_recovery"], flush=True)


if __name__ == "__main__":
    arm, tag, index, target = sys.argv[1:]
    assert tag in TAGS
    with environment(arm) as env:
        run(env, arm, tag, index, Path(target))

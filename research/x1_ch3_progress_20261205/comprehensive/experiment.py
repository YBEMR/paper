"""Controlled X1 experiments. Run serially in one E0 worker."""
import argparse
import csv
import gzip
import json
import os
import sys
import time
from collections import defaultdict
from contextlib import ExitStack
from functools import partial, wraps
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get("X1_PROJECT", HERE.parent))
sys.path.insert(0, str(PROJECT / "formal_energy"))
import formal
from formal import x, px, np
from joint_plant import JointPlant

CFG = json.loads((HERE / "design.json").read_text())
BASE = next(c for c in formal.DESIGN["cases"] if c["id"] == CFG["settings"]["base"])
CLOCK = time.perf_counter
OUT = HERE / "receipts"
OUT.mkdir(exist_ok=True)


def ordered(menus, plant, ini, seconds, reference=False, beam=None):
    """Rank exact pairs or bounded prefixes by the same average-power propagation."""
    states = [(0., (), np.r_[ini, 1., 0.])]
    for n, choices in enumerate(menus):
        candidates = []
        for i, recipe in enumerate(choices):
            p, b = x.average(recipe)
            matrix = plant.mat("average", tuple(p), tuple(b), seconds * 10000)[0]
            for _, prefix, state in states:
                end = matrix @ state
                score = state[9] + (sum(p) + .3) * seconds if reference else end[9]
                if reference:
                    end[9] = score
                candidates.append((round(float(score), 10), prefix + (i,), end))
        candidates.sort(key=lambda item: (item[0], item[1]))
        states = candidates[:beam] if beam and n < len(menus)-1 else candidates
    return [(score, *idx) for score, idx, _ in states]


def run(case, arm, *, ambient=35., limit=80., seed=17, repetition=1, include_plan=False, recover_hot=False, return_record=False, search_rule=None):
    cfg = dict(case)
    if recover_hot:
        cfg["limit_C"] = limit
    formal.menu.cache_clear()
    local={}
    if search_rule:
        from compact.search import local_options
        local=local_options(search_rule,x.CAP)
    deadline_menu = partial(formal.menu, deadline_bounds=True, **local)
    stages = defaultdict(float)
    improvements = []
    clock = CLOCK()
    active = False
    original_eval = x.cm.evaluate
    original_rank = formal.rank_pairs
    original_setup = formal.setup
    method = {"Random": "Proposed", "Cluster": "Proposed", "FixedFinish": "Proposed",
              "PlainQuota": "Proposed", "Unbounded": "Proposed"}.get(arm, arm)

    def measure(name, fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            start = CLOCK()
            try:
                return fn(*args, **kwargs)
            finally:
                stages[name] += CLOCK() - start
        return wrapped

    class Plant(JointPlant):
        def __init__(self, v):
            super().__init__(v)
            self.ambient = self.K @ np.full(8, ambient - 35.)

    def evaluate(model, ledger, initial):
        v, tr = original_eval(model, ledger, initial)
        if limit != 80:
            if v["peak"] > limit + 1e-8:
                v["safe"] = False
            elif v["upper"] <= limit - 1e-7:
                v["safe"] = True
            else:
                tt, power = ledger[:2]
                segments = [(int(t), tuple(z[:8]), tuple(z[8:])) for t, z in zip(np.diff(tt), power)]
                fine = px.eval_plan(model, segments, initial, limit)
                assert abs(fine["J"] - v["J"]) < 1e-7
                v.update(safe=fine["safe"], upper=fine["upper"], peak=fine["peak_samples"], unc=fine["unc"])
        if active and v["safe"] and (not improvements or v["J"] < improvements[-1][1]):
            improvements.append((CLOCK()-clock, v["J"]))
        return v, tr

    def setup(c):
        nonlocal active
        plant, entry, ini, h, jobs, horizon = original_setup(c)
        if c["history_period"] is None:
            h["safe"] = h["entry_peak"] <= limit - 1e-7
        active = True
        return plant, entry, ini, h, jobs, horizon

    def rank(ms, plant, ini, seconds, source):
        if arm == "Random":
            pairs = [(a, b) for a in range(len(ms[0])) for b in range(len(ms[1]))]
            np.random.default_rng(seed).shuffle(pairs)
            return [(i, *ab) for i, ab in enumerate(pairs)], {"admissible_pairs": len(pairs)}
        if ambient == 35 and limit == 80:
            return original_rank(ms, plant, ini, seconds, source)
        if source not in ("Reference", "Proposed"):
            raise ValueError("Unsupported temperature-sweep proxy")
        rows = ordered(ms, plant, ini, seconds, source == "Reference")
        return rows, {"admissible_pairs": len(rows)}

    def cluster(j, ix, q):
        g, d, a, b, off_a, off_b, n_a, n_b = q
        n = np.where(j[:,1] == 0, n_a, n_b)
        shift = np.where(j[:,1] == 0, off_a, off_b)
        return np.where((ix+shift) % n < np.where(j[:,1] == 0, a, b), d, g)

    with ExitStack() as hooks:
        def bind(obj, name, fn):
            hooks.enter_context(patch.object(obj, name, fn))
        bind(x, "JointPlant", Plant)
        bind(formal, "setup", measure("setup", setup))
        bind(formal, "relax", measure("lower_bound", formal.relax))
        bind(formal, "rank_pairs", measure("ranking", rank))
        if arm == "Cluster":
            bind(x, "assignment", cluster)
        if arm == "PlainQuota":
            original = x.quotas
            bind(x, "quotas", lambda count,g,d,analytic,bounds=None: original(count,g,d,False,bounds))
        if arm == "Unbounded":
            deadline_menu = formal.menu
        bind(x, "retime", measure("refine", x.cm.optimize if arm == "FixedFinish" else x.retime))
        # Exclude history evaluation from the certificate timer (already in setup).
        def dispatch_eval(*args):
            return measure("certificate", evaluate)(*args) if active else evaluate(*args)
        bind(x.cm, "evaluate", dispatch_eval)
        try:
            options = {"recover_hot": True} if recover_hot else {}
            if search_rule:
                options["search_rule"]=search_rule
            rec = formal.solve_case(cfg, (method,), measure("menu", deadline_menu), **options)
        except RuntimeError as error:
            if "infeasible" not in str(error).lower():
                raise
            from capacity import witness
            proof = witness(cfg,px.dur)
            if not proof:
                raise
            _,entry,initial,history,jobs,_ = original_setup(cfg)
            rec = dict(jobs=jobs,jobs_hash=x.schedule_hash(jobs),history=history,entry=entry,
                       initial_rise_K=initial,methods={},certificates={},plans={},capacity=proof)
    if return_record:
        return rec
    elapsed = CLOCK()-clock
    stages["other"] = elapsed - sum(stages.values())
    assert stages["other"] >= 0 and elapsed < CFG["wall_s"]
    m = rec["methods"].get(method, {})
    win = m.get("winner")
    assert m.get("certs", 0) <= CFG["certificate_cap"]
    cert = rec["certificates"].get(win, {})
    if win:
        assert abs(improvements[-1][1] - cert["J"]) < 1e-7 and cert["safe"]
    result = dict(case=cfg, arm=arm, ambient=ambient, limit=limit, seed=seed, repetition=repetition,
                  jobs_hash=rec["jobs_hash"], jobs=len(rec["jobs"]), entry=rec["entry"], initial=rec["initial_rise_K"],
                  history=rec["history"], elapsed=elapsed, stages=stages, improvements=improvements,
                  method=m, certificates=rec["certificates"], winner=win, certificate=cert)
    if "capacity" in rec:
        result.update(status="proven_infeasible",capacity=rec["capacity"])
    if include_plan and win:
        result["plan"] = rec["plans"][win]
    return result


def save(path, record):
    raw = json.dumps(record, default=x.cm.serial, separators=(",", ":"), allow_nan=False).encode()
    path.with_suffix(".tmp").write_bytes(gzip.compress(raw, mtime=0))
    path.with_suffix(".tmp").replace(path)


def studies():
    ordinary = list(formal.ORDINARY) + ["CAuWS+joint", "Niknafs+joint", "Proposed",
                "Reference-rank", "Reference-objective", "Random", "FixedFinish", "Cluster", "PlainQuota", "Unbounded"]
    for rep in range(1, 4):
        for arm in ordinary[rep-1:] + ordinary[:rep-1]:
            if rep > 1 and arm in ("Cluster", "FixedFinish", "Unbounded", "PlainQuota"):
                continue
            yield BASE, arm, dict(repetition=rep, seed=CFG["settings"]["ordinary_seeds"][rep-1])
    for ambient, cap, history in [(25,80,None),(40,80,None),(35,49.6,None),(35,50,None),(35,80,2600)]:
        case = dict(BASE, history_period=history)
        for arm in ("Proposed","Reference-objective","Reference-rank"):
            yield case, arm, dict(ambient=ambient, limit=cap)
    # Cross-check timing and ablations at a second workload, including hot history.
    other = next(c for c in formal.DESIGN["cases"] if c["id"] == "D1_25")
    for arm in ("Proposed","Random","FixedFinish","Cluster","PlainQuota","Unbounded"):
        yield other, arm, {}


def main():
    warm = dict(BASE, scene_s=1, counts=[[12,12],[14,14]])
    for arm in ("Li-based","Zhou-based","CAuWS+joint","FixedFinish"):
        run(warm, arm)
    for case, arm, options in studies():
        tag = "_".join(map(str,[case["id"],case["history_period"],options.get("ambient",35),
                                options.get("limit",80),arm,options.get("repetition",1)]))
        path = OUT/(tag+".json.gz")
        if not path.exists():
            result=run(case,arm,**options)
            save(path,result)
            print(tag, round(result["elapsed"],2), result["certificate"].get("J"), flush=True)


if __name__ == "__main__":
    main()

"""Run one-factor controls in isolated workers; do not modify production configuration."""
import gzip
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import partial
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "compact")]
import study

CASES = ("D1_25", "PHHI@49.6", "ratio6_new", "four_mix_8")
REPEATED = ("ratio6_new", "four_mix_8")
LOCAL = ("Recipe1", "Recipe5")
METHODS = ("Zhou-based", "Li-based", "CAuWS-based", "Niknafs-based", "CAuWS+joint", "Niknafs+joint", "Reference-rank")
OUT = HERE / "evidence"


def save(path, obj, default=None):
    path.write_bytes(gzip.compress(json.dumps(obj, default=default, separators=(",", ":"), allow_nan=False).encode(), mtime=0))


def control(tag, arm):
    from synthesis.worker import x
    from compact import search
    with ExitStack() as ctx:
        if arm in LOCAL:
            ctx.enter_context(patch.dict(x.REG, menu_per_pair=int(arm[-1])))
        elif arm == "Quota11":
            ctx.enter_context(patch.object(x, "quotas", partial(x.quotas, endpoints=True)))
        elif arm == "RecipeOnly":
            ctx.enter_context(patch.object(search, "compact_policy",
                lambda counts: (search.RecipeRepresentatives, {"route": "recipe_representatives"})))
        elif arm == "FixedFinish":
            ctx.enter_context(patch.object(x, "retime", x.cm.optimize))
        elif arm == "ReferenceDVFS":
            retime = x.retime
            ctx.enter_context(patch.object(x, "retime", lambda j, p, h, e, ledger, tr: retime(j, p, h, e, ledger, None)))
        elif arm == "NoLink":
            original = search.ForecastSearch.__init__
            def free_only(self, *args, **kwargs):
                original(self, *args, **kwargs)
                self.linked = False
            ctx.enter_context(patch.object(search.ForecastSearch, "__init__", free_only))
        elif arm == "NoPotential":
            for cls in (search.ForecastSearch, search.RecipeRepresentatives):
                ctx.enter_context(patch.object(cls, "potential", staticmethod(lambda *args: 0.)))
        elif arm == "NoRepresentatives":
            ctx.enter_context(patch.object(search.RecipeRepresentatives, "choose",
                                         staticmethod(lambda pool, rule, limit: pool[:limit])))
        else:
            raise ValueError(arm)
        ctx.enter_context(patch.object(study, "path_for", lambda *args: OUT / f"{tag}_{arm}.json.gz"))
        study.worker("MixedPrefix", [tag], 0)
    annotate(OUT / f"{tag}_{arm}.json.gz", arm)


def annotate(path, arm):
    data = json.loads(gzip.decompress(path.read_bytes()))
    assert data["arm"] == "MixedPrefix"
    data["single_factor"] = arm
    save(path, data)


def adjacent(tag):
    from synthesis.worker import algorithm, x
    case = study.condition(tag)
    record = next(algorithm.records([case], METHODS, map_rule="Parent"))
    result = {}
    for arm in METHODS:
        m = record["methods"][arm]
        k = m["winner"]
        cert = record["certificates"].get(k)
        assert m["certs"] <= 24 and not m["timeout"] and m.get("attempts", 0) <= 1536
        if k:
            assert cert["safe"] and x.schedule_hash(record["plans"][k]) == k
        result[arm] = dict(winner=k, certificate=cert, events=m["events"], attempts=m["attempts"],
                           certs=m["certs"], plan=record["plans"].get(k))
    save(OUT / f"{tag}_baselines.json.gz", dict(case=case, jobs_hash=record["jobs_hash"], methods=result), x.cm.serial)


def run(job):
    tag, arm = job
    if not (OUT / f"{tag}_{arm}.json.gz").exists():
        subprocess.run([sys.executable, "-X", "utf8", __file__, arm, tag], check=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if len(sys.argv) == 1:
        jobs = [(t, arm) for t in CASES for arm in LOCAL]
        jobs += [(t, "Quota11") for t in CASES if t != "four_mix_8"]
        jobs += [(t, arm) for t in REPEATED for arm in ("NoLink", "RecipeOnly")]
        jobs += [(t, arm) for t in ("PHHI@49.6", "four_mix_8") for arm in ("FixedFinish", "ReferenceDVFS")]
        jobs += [(t, "NoPotential") for t in ("D1_25", *REPEATED)]
        jobs += [(t, "NoRepresentatives") for t in ("D1_25", "PHHI@49.6")]
        jobs += [(f"same_flow_{ms}", "baselines") for ms in range(19, 25)]
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(run, jobs))
    elif sys.argv[1] == "baselines":
        adjacent(sys.argv[2])
    else:
        control(sys.argv[2], sys.argv[1])

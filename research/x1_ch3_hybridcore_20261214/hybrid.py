"""HybridCore. All changes live in one isolated interpreter and one temporary copy."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import sysconfig
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FROZEN = HERE.parent / "x1_ch3_progress_20261205"
PREV = HERE.parent / "x1_ch3_simplification_20261214"
ARMS = ("Base", "Core", "CoreList", "HybridCore")
TAGS = ("PLLI", "heavy_3", "heavy_8", "four_mix_8", "PHLI@48.32", "PHHI@49.6")


def offline():
    # Run with -I -S. Add the interpreter's package directory without startup plugins.
    if not (sys.flags.isolated and sys.flags.no_site and __debug__):
        raise RuntimeError("Use python -I -S -B -X utf8")
    def reject_network(event, args):
        if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto"):
            raise RuntimeError(f"Offline experiment: {event}")
    sys.addaudithook(reject_network)
    for lib in ("OPENBLAS", "MKL", "OMP", "NUMEXPR", "NUMBA", "BLIS"):
        os.environ[lib + "_NUM_THREADS"] = "1"
    os.environ.update(VECLIB_MAXIMUM_THREADS="1", DOTNET_CLI_TELEMETRY_OPTOUT="1",
                      VSCMD_SKIP_SENDTELEMETRY="1")
    for item in ("platlib", "purelib"):
        path = sysconfig.get_path(item)
        if path not in sys.path:
            sys.path.append(path)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalize(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(type(value).__name__)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                       default=normalize, separators=(",", ":")) + "\n").encode("utf8")


@contextlib.contextmanager
def environment(arm):
    """Run only the setup portion of the previous, checksum-checked research driver."""
    if arm not in ARMS:
        raise ValueError(arm)
    offline()
    script = PREV / "recheck.py"
    src = script.read_text("utf8")
    setup, sep, _ = src.partition("\ntry:\n if name==")
    if not sep:
        raise RuntimeError("Unexpected reference script")
    ns = {"__file__": str(script), "__name__": "__main__"}
    sys.argv = [str(script), str(FROZEN), "long"]
    try:
        exec(compile(setup, str(script), "exec"), ns)
        ns["include"]("dp")
        ns["include"]("combo")
        ns["include"]("lists")
        with contextlib.ExitStack() as ctx:
            if arm == "HybridCore":
                # Core installs integer quotas, the norm certificate and forward_iter.
                # Replace only the additive product generator. No route or budget edits.
                ctx.enter_context(ns["combo"]("Core"))
                ctx.enter_context(patch.object(ns["maps"], "products", ns["products_by_layer"]))
                assert ns["RankedPaths"].iter_until is ns["forward_iter"]
                assert ns["maps"].products is ns["products_by_layer"]
            elif arm != "Base":
                ctx.enter_context(ns["combo"](arm))
            yield ns
    finally:
        if "tmpobj" in ns:
            ns["tmpobj"].cleanup()


class Observe:
    """Hold references during the call. All hashing and expansion audits run afterwards."""
    def __init__(self):
        self.sources = []
        self.yields = []
        self.replays = []
        self.thermal = None
        self.pairs = None
        self.menus = None

    def install(self, env, ctx):
        from synthesis import routing
        maps = env["maps"]
        formal = env["formal"]
        rank = env["RankedPaths"]
        cm = env["x"].cm
        select = routing.select
        products, pair, paths = maps.products, formal.rank_pairs, rank.iter_until
        replay = cm.replay

        def watch_replay(jobs, mode, horizon, entry):
            plan, ok = replay(jobs, mode, horizon, entry)
            self.replays.append((mode, ok))
            return plan, ok

        def capture(rule, inherited, menus, modes, counts, *args, **kw):
            self.menus, self.modes = menus, modes
            ctx.enter_context(patch.object(cm, "replay", watch_replay))
            return select(rule, inherited, menus, modes, counts, *args, **kw)

        def trace_products(groups, weights):
            seen = []
            self.sources.append((groups, weights, seen))
            for path in products(groups, weights):
                seen.append(path)
                yield path

        def trace_rank(instance, deadline):
            self.thermal = instance
            for item in paths(instance, deadline):
                self.yields.append(item)
                yield item

        def trace_pairs(*args, **kw):
            result = pair(*args, **kw)
            self.pairs = result[0]
            return result

        for obj, key, fn in [(routing, "select", capture), (maps, "products", trace_products),
                             (formal, "rank_pairs", trace_pairs), (rank, "iter_until", trace_rank)]:
            ctx.enter_context(patch.object(obj, key, fn))

    def export(self, checks):
        """Store exact input matrices/keys and actual consumed streams for independent checks."""
        if self.menus is None:
            return {}, {}
        source = {"menus": self.menus}
        # Hash each local frequency vector once, using the same dtype for each request.
        source["local_modes"] = [[digest(stage[q].astype("<i8").tobytes()) for q in menu]
                                 for menu, stage in zip(self.menus, self.modes)]
        trace = {"replay": [(digest(m.astype("<i8").tobytes()), bool(ok)) for m, ok in self.replays]}
        if self.thermal is not None:
            r = self.thermal
            source.update(route="thermal", initial=r.initial, blocks=r.blocks)
            trace["consumed"] = self.yields
        elif self.pairs is not None:
            source.update(route="pair", count=len(self.pairs))
            trace["consumed"] = self.pairs[:checks]
        else:
            assert self.sources
            free = self.sources[0][0]
            layer_ids = {id(g): i for i, g in enumerate(free)}
            source.update(route="additive",
                          groups=[[(score, index) for score, index, _ in group] for group in free],
                          stream_layers=[[layer_ids[id(g)] for g in groups] for groups, _, _ in self.sources],
                          weights=[w for _, w, _ in self.sources])
            trace["consumed"] = [v for _, _, v in self.sources]
        return source, trace

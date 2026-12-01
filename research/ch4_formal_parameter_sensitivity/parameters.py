"""Experiment-only clock bindings for the frozen two algorithms."""
from dataclasses import dataclass
from hashlib import sha256
import inspect
from textwrap import dedent


@dataclass(frozen=True)
class Clock:
    chapter: int
    total: int
    split: float
    trigger: float | None = None
    early: float | None = None

    @property
    def tail(self):
        return self.total - self.split


CLOCKS = {
    "A10": Clock(3, 10, 8.5),
    "A20": Clock(3, 20, 17),
    "A30": Clock(3, 30, 25.5),
    "C10": Clock(4, 10, 8.5, 7, 1.5),
    "C20": Clock(4, 20, 17, 14, 3),
    "C30": Clock(4, 30, 25.5, 21, 4.5),
    "R60": Clock(3, 60, 55),
    "C20E1": Clock(4, 20, 17, 14, 1),
    "C20E5": Clock(4, 20, 17, 14, 5),
}
NATIVE = {"A20": "A", "C20": "C", "R60": "R"}


def compile_variant(fn, changes, audit):
    src = dedent(inspect.getsource(fn))
    original = src
    for old, new, count in changes:
        assert src.count(old) == count, (fn.__qualname__, old, src.count(old))
        src = src.replace(old, new)
    ns = {}
    exec(compile(src, inspect.getsourcefile(fn), "exec"), fn.__globals__, ns)
    audit[fn.__qualname__] = dict(original=sha256(original.encode()).hexdigest(),
                                effective=sha256(src.encode()).hexdigest(),
                                changes=changes)
    return ns[fn.__name__]


def bind(route, clock):
    """Bind explicit clock expressions in a single isolated cell process."""
    tr = route.tr
    paired = tr.paired
    tail_refine = paired.online.refine
    total, split = clock.total, clock.split
    audit = {}
    changes = {
        tr.f.search: [
            ("ORIGIN+60", f"ORIGIN+{total}", 1),
            ("limit=[60]", f"limit=[{total}]", 1),
            ("ORIGIN+55", f"ORIGIN+{split}", 2),
            ("limit[0]=55", f"limit[0]={split}", 1),
            ('dest/"search",60)', f'dest/"search",{total})', 1),
        ],
        tr.cold.refine_safe: [("f.ORIGIN+60", f"f.ORIGIN+{total}", 1)],
        paired.hot.census: [('e["t"] > 55', f'e["t"] > {split}', 1)],
        paired.online.select: [
            ("v2.representatives(events,55,mapping)", f"v2.representatives(events,{split},mapping)", 1)
        ],
        tail_refine: [("f.ORIGIN+60", f"f.ORIGIN+{total}", 1)],
    }
    variants = {fn: compile_variant(fn, replacements, audit) for fn, replacements in changes.items()}

    def shorten(fn, cap):
        assert cap == total
        return variants[fn]

    tr.short_clock = shorten
    route.FROZEN_MAIN = compile_variant(route.FROZEN_MAIN, [
        ('"split = limit-3"', f'"split = {split}"', 1),
    ], audit)
    if clock.chapter == 4:
        coord = route.Coordination
        coord.after_record = compile_variant(coord.after_record, [
            ('event["t"]>14', f'event["t"]>{clock.trigger}', 1),
            ("start+3", f"start+{clock.early}", 1),
            ("f.ORIGIN+17", f"f.ORIGIN+{split}", 2),
        ], audit)
        coord.late_best = compile_variant(coord.late_best, [
            ("events,17", f"events,{split}", 1),
            ('e["t"]<=17', f'e["t"]<={split}', 1),
            ("]),17)", f"]),{split})", 1),
        ], audit)
        coord.install = compile_variant(coord.install, [
            ('"f.ORIGIN+20"', f'"f.ORIGIN+{total}"', 1),
        ], audit)
    return audit

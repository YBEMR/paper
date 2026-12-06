"""Warm microbenchmark of removing duplicate quota points after sorting."""
import argparse
import csv
import itertools
import json
from pathlib import Path
import sys
from time import perf_counter

from study import HERE, check_inputs, replace_once, rows


def first_distinct(order, x, y, keep):
    seen = set()
    for index in order:
        pair = int(x[index]), int(y[index])
        if pair in seen:
            continue
        yield pair
        seen.add(pair)
        if len(seen) == keep:
            return


def measure(root, output):
    check_inputs(root)
    sys.path.insert(0, str(root / "formal_energy"))
    import formal
    x = formal.x
    archive = rows(root)
    target = Path(x.__file__)
    frozen = target.read_text(encoding="utf-8")
    source = frozen[frozen.index("def quotas("):frozen.index("\ndef release_index(")]
    source = replace_once(source, "        xy=np.unique(np.stack((X,Y),axis=1),axis=0)\n        X,Y=xy.T\n", "")
    source = replace_once(
        source,
        "        selected=(energy_order[0],load_order[0]) if endpoints else (*energy_order[:3],*load_order[:2])\n"
        "        for ix in selected:\n            answer.add((int(X[ix]),int(Y[ix])))",
        "        answer.update(first_distinct(energy_order,X,Y,1 if endpoints else 3))\n"
        "        answer.update(first_distinct(load_order,X,Y,1 if endpoints else 2))",
    )
    space = {}
    exec(compile(source, str(target), "exec"), dict(vars(x), first_distinct=first_distinct), space)
    alternative = space["quotas"]
    caps = (10000, 9800, 9500, 9000, 8500)
    results = []
    for tag in ("PLLI", "D1_25", "PHHI", "VN10"):
        condition = archive[tag]
        counts = dict.fromkeys(map(tuple, json.loads(condition["counts"])))
        formal.setup(dict(plant=condition["plant"], history_period=None, entry_clock="history_pair",
                          counts=list(counts), scene_s=int(condition["scene_s"]),
                          deadline_ms=int(condition["deadline_ms"]), tail_ms=int(condition["tail_ms"])))
        for count in counts:
            jobs, _ = formal.workload([count], 1, int(condition["deadline_ms"])*10,
                                     int(condition["tail_ms"])*10)
            batch = []
            for g, d in itertools.product(range(8), range(8, 12)):
                box = x.deadline_box(jobs, g, d, x.px.dur)
                if box is not None:
                    batch.append((count, g, d, True, box[:2], caps))
            for endpoints in (False, True):
                expected = [x.quotas(*args, endpoints=endpoints) for args in batch]
                assert [alternative(*args, endpoints=endpoints) for args in batch] == expected
                for repeat in range(1, 8):
                    order = ("frozen", "distinct_after_sort")
                    if repeat % 2 == 0:
                        order = order[::-1]
                    seconds = {}
                    for label in order:
                        fun = x.quotas if label == "frozen" else alternative
                        start = perf_counter()
                        values = [fun(*args, endpoints=endpoints) for args in batch]
                        seconds[label] = perf_counter() - start
                        assert values == expected
                    results.append(dict(tag=tag, counts=str(count), endpoints=endpoints,
                                        frequency_pairs=len(batch), repeat=repeat,
                                        frozen_s=seconds["frozen"], trial_s=seconds["distinct_after_sort"]))
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda value: Path(value).resolve())
    parser.add_argument("--output", type=Path, default=HERE / "data" / "quota_probe.csv")
    args = parser.parse_args()
    measure(args.root, args.output)


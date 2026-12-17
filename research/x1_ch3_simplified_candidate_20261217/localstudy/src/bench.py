"""Single-threaded cold menu timings, excluding JIT warm-up and global search.

Run this file without arguments. Each task dimension gets a fresh, isolated
process. Times are wall times in ms for a one-second template (32 clock pairs).
"""
import argparse
import csv
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

R = Path(__file__).resolve().parents[1]
P = R.parent / 'pilot'
# Existing template IDs and zero-based scene indices, fixed before measurement.
PANEL = {
    2: [('PLLI', 0), ('PLMI', 1), ('heavy_8', 0), ('D1_25', 0), ('D2_25', 0)],
    4: [('balanced_idle', 0), ('balanced_idle', 1), ('four_mix_8', 0),
        ('four_mix_8', 1), ('peak', 1)]
}


def measure(dim, repeats, smoke):
    sys.path[:0] = list(map(str, [R/'src', P, P.parent/'.pythonlibs']))
    from algorithm.algorithm import _worker, registered_cases
    e = _worker()
    import formal, four, platform_four, local
    cases = registered_cases()
    opts = dict(deadline_bounds=True, capacities=tuple(e.PROFILE['capacities_ticks']))
    plant_name = 'P0-S-E0'
    from joint_plant import set_electrical
    set_electrical(e.x.VAR[plant_name])
    if dim == 4:
        platform_four.activate('central')

    def clear():
        formal.menu.cache_clear()
        four.menu.cache_clear()
        four.integer_pool.cache_clear()

    def baseline(n, dl, tail):
        if dim == 2:
            return formal.menu(n, dl, tail, True, 'E0', **opts)
        return four.menu(n, dl, tail, 'E0', **opts)

    methods = {'Base': baseline, 'Exact': local.exact_menu}
    for i, (tag, index) in enumerate(PANEL[dim][:1] if smoke else PANEL[dim]):
        c = cases[tag]
        n = tuple(c['counts'][index])
        assert len(n) == dim and c['plant'] == plant_name
        assert dim == 2 or c['profile'] == 'central'
        args = n, c['deadline_ms']*10, c['tail_ms']*10
        clear()
        expected = baseline(*args)
        assert expected == local.exact_menu(*args), (tag, index)
        for j in range(repeats):
            order = ('Base', 'Exact') if (i+j) % 2 == 0 else ('Exact', 'Base')
            result = {}
            for name in order:
                clear()
                fn = methods[name]
                start = perf_counter_ns()
                got = fn(*args)
                elapsed = perf_counter_ns() - start
                assert got == expected, (name, tag, index, j)
                result[name] = elapsed / 1e6
            yield dict(classes=dim, case=tag, scene=index+1,
                       counts=' '.join(map(str, n)), deadline_ms=c['deadline_ms'],
                       tail_ms=c['tail_ms'], menu_size=len(expected), repeat=j+1,
                       first=order[0], Base_ms=result['Base'], Exact_ms=result['Exact'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dim', type=int, choices=[2, 4], help=argparse.SUPPRESS)
    ap.add_argument('--repeats', type=int, default=6, help='even number of paired trials')
    ap.add_argument('--smoke', action='store_true', help='two pairs on first template, no CSV')
    args = ap.parse_args()
    repeats = 2 if args.smoke else args.repeats
    if repeats < 2 or repeats % 2:
        ap.error('repeats must be a positive even integer')
    if args.dim is not None:
        rows = list(measure(args.dim, repeats, args.smoke))
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
        return

    all_rows = []
    for dim in PANEL:
        cmd = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()),
               '--dim', str(dim), '--repeats', str(repeats)]
        if args.smoke:
            cmd.append('--smoke')
        output = subprocess.check_output(cmd, text=True)
        rows = list(csv.DictReader(output.splitlines()))
        assert len(rows) == repeats*(1 if args.smoke else len(PANEL[dim]))
        all_rows.extend(rows)
        def total(name):
            return sum(median(float(r[name+'_ms']) for r in rows[i:i+repeats])
                       for i in range(0, len(rows), repeats))
        old, new = total('Base'), total('Exact')
        print(f'K={dim}, sum of template medians (ms), Base {old:.3f}, Exact {new:.3f}, '
              f'change {(new / old - 1)*100:+.2f}%', flush=True)
    if not args.smoke:
        (R/'tables').mkdir(exist_ok=True)
        with (R/'tables'/'bench.csv').open('w', newline='', encoding='utf-8-sig') as out:
            writer = csv.DictWriter(out, fieldnames=all_rows[0])
            writer.writeheader()
            writer.writerows(all_rows)


if __name__ == '__main__':
    main()

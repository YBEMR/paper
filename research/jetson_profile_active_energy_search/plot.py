"""Regenerate the vector budget curves from the recorded incumbents."""

import gzip
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.font_manager as fonts
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parent
DISPLAY = {'gpu_hot_B': 'GPU-local B', 'symmetric_B': 'Symmetric B',
           'dla_hot_B': 'DLA-local B', 'symmetric_A': 'Symmetric A'}
LAYOUT = {'steady': 'periodic', 'low_high': 'low to high', 'high_low': 'high to low'}
METHODS = [('Energy-Search', '#273442', '-', 'o'), ('Thermal-Search', '#007080', '--', '^')]


def plot():
    options = {ft.name for ft in fonts.fontManager.ttflist}
    plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Times New Roman' if 'Times New Roman' in options else 'DejaVu Serif'],
                         'font.size': 9, 'axes.linewidth': .7, 'pdf.fonttype': 42,
                         'svg.fonttype': 'none', 'svg.hashsalt': 'xavier-active-search', 'savefig.facecolor': 'white'})
    cases = json.loads((ROOT / 'cases.json').read_text())
    fig, axes = plt.subplots(5, 2, figsize=(7.1, 9.5), sharex=True, layout='constrained')
    mesh = np.linspace(0, 20, 401)
    lines = []
    for ax, case in zip(axes.flat, cases, strict=True):
        with gzip.open(ROOT / (case['name'] + '.json.gz'), 'rt') as source:
            ledger = json.load(source)
        floor = case['lower_bound_J']
        values = []
        handles = []
        for method, color, style, marker in METHODS:
            runs = []
            for run in sorted((v for v in ledger if v['method'] == method), key=lambda v:v['seed']):
                curve = np.full(mesh.shape, np.nan)
                for cpu, _, energy, _ in run['incumbents']:
                    curve[mesh >= cpu] = 100 * (energy/floor - 1)
                runs.append(curve)
            points = np.array(runs)
            defined = np.all(np.isfinite(points), axis=0)
            median = np.full(mesh.shape, np.nan)
            median[defined] = np.median(points[:, defined], axis=0)
            values.extend(median[defined])
            line, = ax.step(mesh, median, where='post', color=color, linestyle=style, linewidth=1.25,
                            marker=marker, markevery=range(4 if method=='Energy-Search' else 26, 401, 45),
                            markersize=3, label=method)
            handles.append(line)
        if not lines:
            lines = handles
        if values:
            low, high = min(values), max(values)
            midpoint = (low + high) / 2
            delta = max(.25, (high-low) * .6)
            ax.set_ylim(midpoint-delta, midpoint+delta)
        model, layout = case['name'].split('-', 1)
        ax.set_title(f"{DISPLAY[model]}, {max(case['rates'])} req/s, {LAYOUT[layout]}", loc='left', fontsize=9)
        ax.set_xticks([0, 5, 10, 15, 20])
        ax.set_xlim(0,20)
        ax.grid(axis='y', color='.88', linewidth=.5)
        ax.spines[['top','right']].set_visible(False)
    fig.supxlabel('Single-core CPU budget (s)')
    fig.supylabel('Safe energy above the relaxation bound (%)')
    fig.legend(lines, [m[0] for m in METHODS], loc='outside upper center', ncol=2, frameon=False)
    fig.savefig(ROOT / 'budget_curves.pdf', metadata={'Title': 'Safe energy versus CPU budget'})
    svg = ROOT / 'budget_curves.svg'
    fig.savefig(svg, metadata={'Title': 'Safe energy versus CPU budget', 'Date': None})
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text(encoding='utf8').splitlines()) + '\n',
                   encoding='utf8', newline='\n')


if __name__ == '__main__':
    plot()

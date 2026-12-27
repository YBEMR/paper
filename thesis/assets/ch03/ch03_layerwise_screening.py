"""Draw a local, illustrative three-scene example of layer-wise candidate screening.

Run: python ch03_layerwise_screening.py
Requires: Python 3.10+, matplotlib, fonttools, Noto Serif CJK SC (regular TTC or OTF).
The scores and W=2 illustrate the search structure, not experimental results.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle, FancyArrowPatch
from fontTools.ttLib import TTCollection, TTFont
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen

OUT = Path(__file__).resolve().parent

def chinese_font(dest):
    path = Path(subprocess.check_output(
        ['fc-match', '-f', '%{file}', 'Noto Serif CJK SC:style=Regular'],
        text=True))
    if path.suffix.lower() == '.ttc':
        collection = TTCollection(path)
        selected = next((f for f in collection.fonts
                         if 'Noto Serif CJK SC' in f['name'].getDebugName(1)), None)
        if selected is None:
            raise RuntimeError('Noto Serif CJK SC was not found in the collection')
    else:
        selected = TTFont(path)
    if 'glyf' in selected:
        face = dest / 'NotoSerifCJK-SC.ttf'
        selected.save(face)
        return FontProperties(fname=str(face), size=9.7)

    # Matplotlib's PDF TrueType writer expects quadratic outlines. Convert only
    # the glyphs used in the figure from the installed CFF face, preserving its
    # metrics; the source font is not distributed and the PDF embeds its subset.
    chars = set('场景 空组合完整时序检验与电热评价各层按累计评分和设备映射筛选保留淘汰框内数值为示意：123W=2')
    chars.update(chr(i) for i in range(32,127))
    cmap = {c:g for c,g in selected.getBestCmap().items() if chr(c) in chars}
    glyphset = selected.getGlyphSet()
    order = ['.notdef'] + sorted(set(cmap.values())- {'.notdef'})
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(glyphset)
        glyphset[name].draw(Cu2QuPen(pen, max_err=0.7, reverse_direction=True))
        glyphs[name] = pen.glyph()
    fb = FontBuilder(selected['head'].unitsPerEm, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g:selected['hmtx'][g] for g in order})
    fb.setupHorizontalHeader(ascent=selected['hhea'].ascent, descent=selected['hhea'].descent)
    fb.setupNameTable({'familyName':'Noto Serif CJK SC Figure Subset',
                       'styleName':'Regular', 'uniqueFontIdentifier':'NotoSerifCJKSCFigureSubset',
                       'fullName':'Noto Serif CJK SC Figure Subset',
                       'psName':'NotoSerifCJKSCFigureSubset'})
    fb.setupOS2(sTypoAscender=selected['OS/2'].sTypoAscender,
                sTypoDescender=selected['OS/2'].sTypoDescender,
                usWinAscent=selected['OS/2'].usWinAscent,
                usWinDescent=selected['OS/2'].usWinDescent)
    fb.setupPost()
    face = dest / 'NotoSerifCJK-SC.ttf'
    fb.save(face)
    return FontProperties(fname=str(face), size=9.7)

def draw():
    with TemporaryDirectory() as tmp:
        cn = chinese_font(Path(tmp))
        mpl.rcParams.update({
            'font.family': 'serif', 'font.serif': ['STIXGeneral'],
            'mathtext.fontset': 'stix', 'font.size': 10.5,
            'pdf.fonttype': 42, 'axes.unicode_minus': False,
        })
        fig = plt.figure(figsize=(14.7/2.54, 6.3/2.54), facecolor='white')
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set(xlim=(0,14.7), ylim=(0,6.3), aspect='equal')
        ax.axis('off')
        dark, gray, fill = '#151515', '#777777', '#AFCDE2'
        # One template per scene. All local mappings within a scene are distinct,
        # so the first W paths in ascending score order have different mappings.
        menus = ({'a': 5, 'b': 7, 'c': 8}, {'d': 4, 'e': 7}, {'f': 3, 'g': 4})
        W = 2
        cols = (2.98, 6.34, 9.96)
        widths = (1.66, 2.12, 2.58)
        rows = ((4.15, 2.84, 1.53), (4.49, 3.47, 2.45, 1.43),
                (4.49, 3.47, 2.45, 1.43))
        nodes = {'': (.75, 3.12, 1.19, .62, None)}
        edges = []
        totals = {'': 0}
        keep = ['']
        for i, menu in enumerate(menus):
            children = [p + q for p in keep for q in menu]
            for p in children:
                totals[p] = totals[p[:-1]] + menu[p[-1]]
            keep = sorted(children, key=lambda p: (totals[p], p))[:W]
            for p, y in zip(children, rows[i], strict=True):
                nodes[p] = (cols[i], y, widths[i], .64, p in keep)
                edges.append((p[:-1], p))
        assert keep == ['adf', 'adg'] and [totals[p] for p in keep] == [12, 13]
        nodes['end'] = (13.36, 3.98, 2.35, 1.12, None)
        edges.extend((p, 'end') for p in keep)

        for start, stop in edges:
            x, y, w, h, _ = nodes[start]
            X, Y, width, height, retained = nodes[stop]
            ax.add_patch(FancyArrowPatch((x+w/2, y), (X-width/2, Y),
                         arrowstyle='-|>', mutation_scale=7,
                         linewidth=.72, color=dark if retained is not False else gray,
                         shrinkA=1.1, shrinkB=1.1, zorder=1))
        for key, (x, y, w, h, retained) in nodes.items():
            edge = gray if retained is False else dark
            ax.add_patch(Rectangle((x-w/2, y-h/2), w, h,
                         facecolor=fill if retained else ('#C1D9B4' if key=='end' else 'white'),
                         edgecolor=edge, linestyle=(0,(3,2)) if retained is False else '-',
                         linewidth=.85, zorder=2))
            if key == 'end':
                ax.text(x, y, '完整时序检验\n与电热评价', ha='center', va='center',
                        fontproperties=cn, linespacing=1.35, fontsize=9.1)
            elif key == '':
                ax.text(x, y, r'$\varnothing$', ha='center', va='center')
            else:
                # Separate the cumulative score from the configuration tuple.
                split = x+w/2-.65
                ax.plot([split,split], [y-h/2+.07,y+h/2-.07], lw=.55, color=edge)
                ax.text(x-.325, y, '$('+','.join(key)+')$', ha='center', va='center')
                ax.text(split+.325, y, str(totals[key]), ha='center', va='center')
        ax.text(.75, 3.79, '空组合', ha='center', va='center', fontproperties=cn)
        for s, (x, menu) in enumerate(zip(cols, menus), 1):
            ax.text(x, 5.95, f'场景 {s}', fontproperties=cn, ha='center', va='center')
            scores = r',\;'.join(rf'{q}\!:\!{v}' for q, v in menu.items())
            ax.text(x, 5.38, '$'+scores+'$', ha='center', va='center')
        for x, label, color, style in [(1.38, '保留组合', fill, '-'),
                                       (4.51, '淘汰组合', 'white', (0,(3,2)))]:
            ax.add_patch(Rectangle((x,.31),.52,.37,facecolor=color,
                                   edgecolor=dark,linewidth=.8,linestyle=style))
            ax.text(x+.68,.49,label,ha='left',va='center',fontproperties=cn)
        ax.text(7.73,.49,'框内数值为累计评分',ha='left',va='center',fontproperties=cn)
        ax.text(12.38,.49,rf'$W={W}$',ha='left',va='center')
        fig.savefig(OUT/'ch03_layerwise_screening.pdf',
                    metadata={'Title':'Layer-wise screening of multi-scenario configuration combinations',
                              'Creator':'Matplotlib / ch03_layerwise_screening.py'})
        fig.savefig(OUT/'ch03_layerwise_screening.png',dpi=300)
        plt.close(fig)

if __name__ == '__main__':
    draw()

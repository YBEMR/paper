"""Draw a local, illustrative three-scene example of layer-wise candidate screening.

Run: python ch03_layerwise_screening.py
Requires: matplotlib, fonttools, Noto Serif CJK SC (regular TTC or OTF).
The labels and W=2 illustrate the search structure, not experimental results.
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
    chars = set('场景 空组合完整时序检验与电热评价各层按累计评分和设备映射筛选保留淘汰示意：123W=2')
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
        # Candidate nodes: (x, y, width, height, retained, LaTeX label).
        # Each child is formed by extending its unique retained parent.
        nodes = {
            'root': (0.85, 3.32, 1.24, .57, None, r'$\varnothing$'),
            'a': (3.0, 4.30, 1.28, .57, True, r'$(a)$'),
            'b': (3.0, 2.93, 1.28, .57, True, r'$(b)$'),
            'c': (3.0, 1.56, 1.28, .57, False, r'$(c)$'),
            'ad': (6.35, 4.58, 1.70, .57, True, r'$(a,d)$'),
            'ae': (6.35, 3.65, 1.70, .57, False, r'$(a,e)$'),
            'bd': (6.35, 2.62, 1.70, .57, False, r'$(b,d)$'),
            'be': (6.35, 1.69, 1.70, .57, True, r'$(b,e)$'),
            'adf': (9.96, 4.58, 2.05, .57, True, r'$(a,d,f)$'),
            'adg': (9.96, 3.65, 2.05, .57, False, r'$(a,d,g)$'),
            'bef': (9.96, 2.62, 2.05, .57, False, r'$(b,e,f)$'),
            'beg': (9.96, 1.69, 2.05, .57, True, r'$(b,e,g)$'),
            'end': (13.42, 3.15, 2.30, 1.03, None, '完整时序检验\n与电热评价'),
        }
        edges = [('root','a'),('root','b'),('root','c'),
                 ('a','ad'),('a','ae'),('b','bd'),('b','be'),
                 ('ad','adf'),('ad','adg'),('be','bef'),('be','beg'),
                 ('adf','end'),('beg','end')]
        for start, stop in edges:
            x,y,w,h,*_ = nodes[start]
            X,Y,W,H,keep,_ = nodes[stop]
            ax.add_patch(FancyArrowPatch((x+w/2,y),(X-W/2,Y),
                         arrowstyle='-|>',mutation_scale=7,
                         linewidth=.72,color=dark if keep is not False else gray,
                         shrinkA=1.1,shrinkB=1.1,zorder=1))
        for key, (x,y,w,h,keep,label) in nodes.items():
            ax.add_patch(Rectangle((x-w/2,y-h/2),w,h,
                         facecolor=fill if keep is True else ('#C1D9B4' if key=='end' else 'white'),
                         edgecolor=gray if keep is False else dark,
                         linestyle=(0,(3,2)) if keep is False else '-',
                         linewidth=.85,zorder=2))
            ax.text(x,y,label,ha='center',va='center',
                    fontproperties=cn if key=='end' else None,
                    color=dark,linespacing=1.35,zorder=3,fontsize=9.1 if key=='end' else 10.5)
        ax.text(.85,4.00,'空组合',ha='center',va='center',fontproperties=cn)
        for x,s,m in [(3.0,1,'a,b,c'),(6.35,2,'d,e'),(9.96,3,'f,g')]:
            ax.text(x,5.86,f'场景 {s}',fontproperties=cn,ha='center',va='center')
            ax.text(x,5.40,rf'$\mathcal{{M}}_{s}=\{{{m}\}}$',ha='center',va='center')
        # Connecting arrows and the three layer columns make the expansion explicit.
        # A dashed rectangle is screened out, and therefore has no outgoing edge.
        ax.text(6.68,.95,'各层按累计评分和设备映射筛选',fontproperties=cn,
                ha='center',va='center')
        ax.add_patch(Rectangle((2.33,.23),.52,.39,facecolor=fill,
                               edgecolor=dark,linewidth=.85))
        ax.text(3.0,.425,'保留组合',fontproperties=cn,ha='left',va='center')
        ax.add_patch(Rectangle((6.14,.23),.52,.39,facecolor='white',
                      edgecolor=gray,linestyle=(0,(3,2)),linewidth=.85))
        ax.text(6.81,.425,'淘汰组合',fontproperties=cn,ha='left',va='center')
        ax.text(10.3,.425,'示意：',fontproperties=cn,ha='left',va='center')
        ax.text(11.46,.425,r'$W=2$',ha='left',va='center')
        fig.savefig(OUT/'ch03_layerwise_screening.pdf',
                    metadata={'Title':'Layer-wise screening of multi-scenario configuration combinations',
                              'Creator':'Matplotlib / ch03_layerwise_screening.py'})
        fig.savefig(OUT/'ch03_layerwise_screening.png',dpi=300)
        plt.close(fig)

if __name__ == '__main__':
    draw()

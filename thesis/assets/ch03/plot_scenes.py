"""Experiment 3. Run with --repo /path/to/paper or --data DIR containing
manifest.json, tables/paired.csv and tables/five_way.csv. No solver needed.
Input files pinned to YBEMR/paper at 5834d548f6ab77ade305da44067fe69b0403908a.
Requires Python 3.12, Matplotlib 3.10, fontTools, NumPy and Noto Serif CJK SC.
"""
import argparse, lzma, csv, hashlib, json, subprocess, tempfile
from pathlib import Path
from statistics import fmean
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repo',type=Path,default=Path.cwd())
parser.add_argument('--data',type=Path)
parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
parser.add_argument('--extras',action='store_true',help='Also export PNG, statistics and check counts (requires tables/calls2.csv.xz)')
opt=parser.parse_args()
out=opt.out
out.mkdir(parents=True,exist_ok=True)
base=opt.repo/"research"
def data(rel,sha):
    folder="x1_ch3_exact_five_20261226" if rel=='manifest.json' else "x1_ch3_exact_plus_slim_20261226"
    file=(opt.data or base/folder)/rel
    if hashlib.sha256(file.read_bytes()).hexdigest()!=sha: raise ValueError(str(file))
    return file
manifest=json.loads(data("manifest.json","cab0973ab81b977b5011860040b907109b8f1665f181abdcb3a9a40d48d12bc6").read_text())
with data("tables/paired.csv","3672495408ebb63cbf02a9558413ecfc908bb497fafb58193bf570ace0033d9a").open() as fp:
    rows={x["tag"]:x for x in csv.DictReader(fp)}
with data("tables/five_way.csv","6138b15d823977b4849f95cdbd30dbdb08e92f9a67b4fb423a22f9f92eaa38c6").open() as fp:
    check={x['arm']:x for x in csv.DictReader(fp) if x['version']=='Lean' and x['panel']=='scenes'}
arms=['Lean','Zhou','Li','CAuWS','Yao-GE']
labels=['MixedPrefix','Zhou','Li','CAuWS','Yao']
levels=list(range(2,9))
def ok(t,a): return rows[t][a+'_status']=='ok'
def energy(t,a):return float(rows[t][a+'_J'])
def cpu(t,a):return float(rows[t][a+'_cpu_s'])*1000
def summarize(ts):
    active=[a for a in arms if any(ok(t,a) for t in ts)]
    assert active==arms
    co=[t for t in ts if all(ok(t,a) for a in active)]
    assert co
    for a,name in zip(arms,labels):
        sol=sum(ok(t,a) for t in ts)
        assert all(cpu(t,a)>0 for t in ts)
        yield dict(algorithm=name,total=len(ts),solved=sol,success_pct=100*sol/len(ts),
            common=len(co),mean_J=fmean(energy(t,a) for t in co),
            saving_pct=fmean(100*(1-energy(t,'Lean')/energy(t,a)) for t in co),
            mean_cpu_ms=fmean(cpu(t,a) for t in ts))
layout=[x for x in manifest['layout'] if x['axis']=='scenes']
by_pair={(x['level'],x['pair']):x['tag'] for x in layout}
assert len(layout)==len(by_pair)==350
panels={}
tags=[]
records=[]
for level in levels:
    ts=[]
    for i in range(1,51):
        t=by_pair[level,i]
        ref=manifest['cases'][by_pair[8,i]]['counts']
        assert manifest['cases'][t]['counts']==ref[:level]
        assert all(len(v)==2 and sum(v)==128 for v in ref)
        assert tuple(int(rows[t][h]) for h in ('classes','rate','deadline_ms','scenes','ambient'))==(2,128,35,level,35)
        ts.append(t)
    tags.extend(ts)
    panels[level]=list(summarize(ts))
    records.extend(dict(scenes=level,**m) for m in panels[level])
assert len(set(tags))==350
for a,m in zip(arms,summarize(tags)):
    c=check[a]
    assert int(c['common'])==m['common']==320 and m['solved']==int(c['solved'])
    assert abs(m['mean_J']-float(c['J']))<1e-9 and abs(m['mean_cpu_ms']-float(c['cpu_ms']))<1e-7
    records.append(dict(scenes='all',**m))
    print(m)
if opt.extras:
    with (out/'ch03_exp_scenes_data.csv').open('w',newline='',encoding='utf-8-sig') as fp:
        writer=csv.DictWriter(fp,list(records[0]))
        writer.writeheader()
        writer.writerows(records)

    # Check savings when the same base workloads are retained at every scene count.
    matched=[i for i in range(1,51) if all(ok(by_pair[level,i],a) for level in levels for a in arms)]
    assert len(matched)==32
    with (out/'ch03_exp_scenes_matched.csv').open('w',newline='',encoding='utf-8-sig') as fp:
        writer=csv.DictWriter(fp,list(records[0]))
        writer.writeheader()
        for level in levels:
            for m in summarize([by_pair[level,i] for i in matched]):
                writer.writerow(dict(scenes=level,**m))

    # Complete candidate counts used in the text (the same second-batch Lean calls).
    raw=data("tables/calls2.csv.xz","0eef230a2c27dbc02a8e5d96b2480a8d9e79998ba06890e1bb1a450751f08247")
    with lzma.open(raw,'rt') as fp:
        calls={x['tag']:x for x in csv.DictReader(fp) if x['arm']=='Lean' and x['batch']=='2'}
    for level in levels:
        tt=[by_pair[level,i] for i in range(1,51)]
        assert all(calls[t]['status']=='ok' and int(calls[t]['tuned'])<=4 for t in tt)
        print(level,'mean combinations checked',fmean(int(calls[t]['checks']) for t in tt))

# Embed vector text with the same font conversion as the thesis figure scripts.
available={f.name for f in font_manager.fontManager.ttflist}
latin=next((n for n in ["Times New Roman","Liberation Serif","DejaVu Serif"] if n in available),"DejaVu Serif")
# XeLaTeX/PDF viewers must receive a genuine TrueType face, not a CFF/OTF
# face declared as TrueType. Convert the installed Noto Serif SC glyphs to
# quadratic outlines using the same approach as the chapter's existing figures.
from fontTools.ttLib import TTCollection, TTFont
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen
font_temp=tempfile.TemporaryDirectory()
def chinese_font(dest):
    source=Path(subprocess.check_output(["fc-match","-f","%{file}","Noto Serif CJK SC:style=Regular"],text=True))
    if source.suffix.lower()==".ttc":
        selected=next(f for f in TTCollection(source).fonts if "Noto Serif CJK SC" in f["name"].getDebugName(1))
    else:
        selected=TTFont(source)
    # Include all non-ASCII characters in the script's chart labels, and ASCII.
    chars={chr(i) for i in range(32,127)}|{c for c in Path(__file__).read_text(encoding="utf-8") if ord(c)>127}
    cmap={c:g for c,g in selected.getBestCmap().items() if chr(c) in chars}
    if not all(ord(c) in cmap for c in chars if '\u4e00'<=c<='\u9fff'):
        raise RuntimeError("Missing Chinese glyphs from the installed SC font")
    gs=selected.getGlyphSet(); order=[".notdef"]+sorted(set(cmap.values())-{".notdef"})
    glyphs={}
    for n in order:
        pen=TTGlyphPen(gs)
        gs[n].draw(Cu2QuPen(pen,max_err=.7,reverse_direction=True))
        glyphs[n]=pen.glyph()
    fb=FontBuilder(selected["head"].unitsPerEm,isTTF=True)
    fb.setupGlyphOrder(order);fb.setupCharacterMap(cmap);fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g:selected["hmtx"][g] for g in order})
    fb.setupHorizontalHeader(ascent=selected["hhea"].ascent,descent=selected["hhea"].descent)
    fb.setupNameTable({"familyName":"Noto Serif CJK SC Experiment Subset","styleName":"Regular","uniqueFontIdentifier":"NotoSerifCJKSCExperiment","fullName":"Noto Serif CJK SC Experiment Subset","psName":"NotoSerifCJKSCExperiment"})
    fb.setupOS2(sTypoAscender=selected["OS/2"].sTypoAscender,sTypoDescender=selected["OS/2"].sTypoDescender,usWinAscent=selected["OS/2"].usWinAscent,usWinDescent=selected["OS/2"].usWinDescent)
    fb.setupPost()
    face=dest/"NotoSerifCJKSCExperiment.ttf";fb.save(face);return face
face=chinese_font(Path(font_temp.name));font_manager.fontManager.addfont(str(face))
chinese=font_manager.FontProperties(fname=str(face)).get_name()

plt.rcParams.update({"font.family":[latin,chinese],"font.size":9.5,"axes.labelsize":9.4,
    "xtick.labelsize":9,"ytick.labelsize":9,"axes.linewidth":.62,"axes.unicode_minus":False,
    "xtick.direction":"out","ytick.direction":"out","xtick.major.size":2.2,"ytick.major.size":2.2,
    "xtick.major.width":.55,"ytick.major.width":.55,"pdf.fonttype":42,
    "hatch.linewidth":.32,"savefig.facecolor":"white"})
colors=['#A23C39','#45749F','#5A8754','#BD8B34','#7B7298']
hatches=['','////','\\\\\\\\','...','xx']
from matplotlib.lines import Line2D
from matplotlib.legend_handler import HandlerTuple
from matplotlib.ticker import NullLocator
fig=plt.figure(figsize=(6.65,5.56))
gs=fig.add_gridspec(2,2,left=.105,right=.992,bottom=.088,top=.877,wspace=.29,hspace=.43,height_ratios=[1,1.10])
axes=[fig.add_subplot(gs[0,i]) for i in range(2)]+[fig.add_subplot(gs[1,:])]
styles=['-',(0,(5,2)),(0,(4,1.5,1,1.5)),(0,(2,1.5)),(0,(1,1.4))]
marks=['o','s','^','D','v']
def style(z):
    return dict(color=colors[z],ls=styles[z],lw=1.18,marker=marks[z],markersize=[3.9,6.2,4.9,4.9,4.9][z],
                markerfacecolor='white' if z else colors[z],markeredgewidth=1.0)
handles=[(Patch(facecolor=c,edgecolor='#23272b',hatch=h,linewidth=.42),
           Line2D([],[],**style(z))) for z,(c,h) in enumerate(zip(colors,hatches))]
fig.legend(handles,labels,handler_map={tuple: HandlerTuple(ndivide=None,pad=.17)},
    loc='upper center',bbox_to_anchor=(.515,1.005),frameon=False,ncol=5,fontsize=9.4,
    columnspacing=.94,handletextpad=.4,handlelength=2.7)
x=np.arange(len(levels))
titles=['(a) 系统总能耗','(b) 求解率','(c) 计算时间（纵轴采用对数坐标）']
for i,ax in enumerate(axes):
    ax.set_axisbelow(True)
    ax.spines[['right','top']].set_visible(False)
    ax.set_xticks(x,levels)
    ax.set_xlim((-.54,6.54) if i<2 else (-.18,6.18))
    ax.set_xlabel('场景数量',labelpad=1.7)
    ax.tick_params(pad=2)
    ax.set_title(titles[i],fontsize=10.3,pad=5)
    ax.grid(axis='y',color='#b9bfc7',lw=.43,linestyle=(0,(2,2)))
    if i<2:
        key=['mean_J','success_pct'][i]
        for z in range(5):
            vals=[panels[r][z][key] for r in levels]
            ax.bar(x+(z-2)*.165, vals, width=.153, facecolor=colors[z],
                   edgecolor='#22262b',linewidth=.34,hatch=hatches[z],zorder=3)
        ax.set_ylim(0,108 if i else 180)
        ax.set_yticks(range(0,101,20) if i else range(0,161,40))
        ax.set_ylabel('求解率（%）' if i else '平均系统总能耗（J）',labelpad=2)
        if not i:
            for u,r in enumerate(levels):
                ax.text(u,169,f"{panels[r][0]['common']} 组",fontsize=7.9,
                        ha='center',va='center',color='#22262b')
    else:
        ax.set_yscale('log')
        ax.set_ylim(100,180000)
        ticks=[100,300,1000,3000,10000,30000,100000]
        ax.set_yticks(ticks, [str(t) for t in ticks])
        ax.yaxis.set_minor_locator(NullLocator())
        ax.set_ylabel('平均计算时间（ms）',labelpad=2)
        for z in [3,1,2,4,0]:
            ax.plot(x,[panels[r][z]['mean_cpu_ms'] for r in levels],**style(z))
for ext in (['pdf','png'] if opt.extras else ['pdf']):
    fig.savefig(out/('ch03_exp_scenes.'+ext),metadata={'CreationDate':None} if ext=='pdf' else None,dpi=350,bbox_inches='tight',pad_inches=.045)
plt.close(fig)

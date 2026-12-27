"""Experiment 1. Run with --repo /path/to/paper or --data DIR containing
manifest.json, tables/paired.csv and tables/five_way.csv. No solver needed.
Input files pinned to YBEMR/paper at 5834d548f6ab77ade305da44067fe69b0403908a.
Requires Python 3.12, Matplotlib 3.10, fontTools, NumPy and Noto Serif CJK SC.
"""
import argparse, csv, hashlib, json, subprocess, tempfile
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
parser.add_argument('--extras',action='store_true',help='Also export PNG and per-group statistics')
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
    check={x['arm']:x for x in csv.DictReader(fp) if x['version']=='Lean' and x['panel']=='rate'}
arms=['Lean','Zhou','Li','CAuWS','Yao-GE']
labels=['MixedPrefix','Zhou','Li','CAuWS','Yao']
rates=[80,96,112,128,144,160]
def ok(t,a): return rows[t][a+'_status']=='ok'
def energy(t,a):return float(rows[t][a+'_J'])
def summarize(ts):
    co=[t for t in ts if all(ok(t,a) for a in arms)]
    for a,name in zip(arms,labels):
        sol=sum(ok(t,a) for t in ts)
        yield dict(algorithm=name,total=len(ts),solved=sol,success_pct=100*sol/len(ts),
            common=len(co),mean_J=fmean(energy(t,a) for t in co),
            saving_pct=fmean(100*(1-energy(t,'Lean')/energy(t,a)) for t in co))
panels={}
tags=[]
records=[]
for k in (2,4):
    for r in rates:
        ts=[x['tag'] for x in manifest['layout'] if x['axis']=='rate' and x['classes']==k and x['level']==r]
        assert len(ts)==50
        assert all(tuple(int(rows[t][h]) for h in ('classes','rate','deadline_ms','scenes','ambient'))==(k,r,35,2,35) for t in ts)
        tags.extend(ts)
        panels[k,r]=list(summarize(ts))
        records.extend(dict(classes=k,rate_per_s=r,**m) for m in panels[k,r])
assert len(set(tags))==len(tags)==600
for a,m in zip(arms,summarize(tags)):
    c=check[a]
    assert int(c['common'])==m['common']==525 and m['solved']==int(c['solved'])
    assert abs(m['mean_J']-float(c['J']))<1e-9
    print(m)
if opt.extras:
    with (out/'ch03_exp_load.csv').open('w',newline='',encoding='utf-8-sig') as fp:
        writer=csv.DictWriter(fp,list(records[0]))
        writer.writeheader()
        writer.writerows(records)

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
fig,axes=plt.subplots(2,2,figsize=(6.55,5.12))
fig.subplots_adjust(left=.089,right=.993,bottom=.098,top=.862,wspace=.25,hspace=.51)
handles=[Patch(facecolor=c,edgecolor='#23272b',hatch=h,linewidth=.4,label=n)
         for c,h,n in zip(colors,hatches,labels)]
fig.legend(handles=handles,loc='upper center',bbox_to_anchor=(.527,1.0),frameon=False,
           ncol=5,fontsize=10,handlelength=1.6,handletextpad=.45,columnspacing=1.35)
for i,key in enumerate(('mean_J','success_pct')):
    for j,k in enumerate((2,4)):
        ax=axes[i,j]
        ax.set_axisbelow(True)
        x=np.arange(len(rates))
        for z in range(5):
            vals=[panels[k,r][z][key] for r in rates]
            ax.bar(x+(z-2)*.165,vals,width=.153,facecolor=colors[z],edgecolor='#22262b',
                   linewidth=.35,hatch=hatches[z],zorder=3)
        ax.set_xticks(x,rates)
        ax.set_xlim(-.54,5.54)
        ax.set_ylim(0,106 if i else 49)
        ax.set_yticks(range(0,101,20) if i else range(0,41,10))
        ax.set_ylabel('求解率（%）' if i else '平均系统总能耗（J）',labelpad=2)
        ax.set_xlabel('请求速率（请求/s）',labelpad=1.7)
        ax.grid(axis='y',color='#c1c6cc',lw=.42,linestyle=(0,(2,2)))
        ax.spines[['right','top']].set_visible(False)
        ax.tick_params(pad=2)
        ax.set_title('('+ 'abcd'[2*i+j] +') '+ ('两类' if k==2 else '四类')+'任务的'+('求解率' if i else '系统总能耗'),fontsize=10.4,pad=5)
        if not i:
            for u,r in enumerate(rates):
                num=panels[k,r][0]['common']
                ax.text(u,45.4,f'{num} 组',fontsize=8.1,ha='center',va='center',
                        color='#272b32')
for ext in (['pdf','png'] if opt.extras else ['pdf']):
    fig.savefig(out/('ch03_exp_load.'+ext),metadata={'CreationDate':None} if ext=='pdf' else None,dpi=350,bbox_inches='tight',pad_inches=.04)
plt.close(fig)

"""Experiment 4. Run with --repo /path/to/paper or --data DIR containing
manifest.json, tables/joint.csv and tables/calls2.csv.xz. No solver needed.
Input files pinned to YBEMR/paper at 5834d548f6ab77ade305da44067fe69b0403908a.
Requires Python 3.12, Matplotlib 3.10, fontTools, NumPy and Noto Serif CJK SC.
"""
import lzma, argparse, csv, hashlib, json, subprocess, tempfile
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
parser.add_argument('--extras',action='store_true',help='Also export PNG and statistics')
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
levels=list(range(2,9))
A,B="Lean","I_Lean"
with data("tables/joint.csv","e0e5635f2b461e38e916bf3c3c974172493484849be1114b283313506fcf3aee").open() as fp:
    check={r['scenes']:r for r in csv.DictReader(fp) if (r['A'],r['B'])==(A,B)}
pairs={(x['level'],x['pair']):x['tag'] for x in manifest['layout'] if x['axis']=='scenes'}
assert len(pairs)==len(set(pairs.values()))==350
tags=set(pairs.values())
calls={}
with lzma.open(data("tables/calls2.csv.xz","0eef230a2c27dbc02a8e5d96b2480a8d9e79998ba06890e1bb1a450751f08247"),'rt') as fp:
    for r in csv.DictReader(fp):
        key=(r['arm'],r['tag'])
        if key[0] in (A,B) and key[1] in tags:
            assert r['batch']=='2' and key not in calls
            calls[key]=r
assert len(calls)==700
def ok(a,t):return calls[a,t]['status']=='ok'
def energy(a,t):return float(calls[a,t]['J'])
def cpu(a,t):return float(calls[a,t]['cpu_s'])*1000
def mean_time(a,ts):return fmean(cpu(a,t) for t in ts)
for (s,i),t in pairs.items():
    case=manifest['cases'][t]
    assert case['counts']==manifest['cases'][pairs[8,i]]['counts'][:s]
    assert case['deadline_ms']==35 and case['ambient_C']==35
    assert all(len(n)==2 and sum(n)==128 for n in case['counts'])
    x,y=calls[A,t],calls[B,t]
    assert x['menu_hash'] and x['menu_hash']==y['menu_hash']
    assert ok(A,t) and int(y['checks'])==1 and 1<=int(x['tuned'])<=4
    if not ok(B,t):
        assert y['status']=='timing' and y['tuned']==y['seeds']=='0' and not y['J']
    else:
        assert y['tuned']==y['seeds']=='1'
def summarize(level,ts):
    co=[t for t in ts if ok(A,t) and ok(B,t)]
    fail=[t for t in ts if not ok(B,t)]
    delta=[energy(B,t)-energy(A,t) for t in co]
    assert all(v>=-1e-6 for v in delta)
    row=dict(scenes=level,n=len(ts),solved_a=sum(ok(A,t) for t in ts),
        solved_b=sum(ok(B,t) for t in ts),common=len(co),
        pct_a=100*sum(ok(A,t) for t in ts)/len(ts),pct_b=100*sum(ok(B,t) for t in ts)/len(ts),
        J_a=fmean(energy(A,t) for t in co),J_b=fmean(energy(B,t) for t in co),
        energy_delta_pct=fmean(100*(energy(A,t)/energy(B,t)-1) for t in co),
        a_better=sum(v>1e-6 for v in delta),tie=sum(abs(v)<=1e-6 for v in delta),
        same_plan=sum(calls[A,t]['winner']==calls[B,t]['winner'] for t in co),
        cpu_a_ms=mean_time(A,ts),cpu_b_ms=mean_time(B,ts),
        common_cpu_a_ms=mean_time(A,co),common_cpu_b_ms=mean_time(B,co))
    for k,v in row.items():
        if k!='scenes':
            assert abs(float(check[str(level)][k])-v)<1e-8,(level,k,v)
    row['saving_pct']=-row.pop('energy_delta_pct')
    row.update(failed_timing_b=len(fail),failed_cpu_b_ms=mean_time(B,fail))
    return row
rows=[summarize(s,[pairs[s,i] for i in range(1,51)]) for s in levels]
overall=summarize('all',sorted(tags))
print(overall)
if opt.extras:
    with (out/'ch03_exp_joint_data.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(overall))
        w.writeheader()
        w.writerows(rows+[overall])
    # Check the same base streams across nested prefixes (do not treat them as independent replications).
    with (out/'ch03_exp_joint_prefixes.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['pair']+[f'independent_{s}' for s in levels])
        for i in range(1,51):
            flags=[int(ok(B,pairs[s,i])) for s in levels]
            assert flags==sorted(flags,reverse=True)
            w.writerow([i]+flags)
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
from matplotlib.lines import Line2D
from matplotlib.legend_handler import HandlerTuple
colors=['#A23C39','#45749F']
hatches=['','////']
names=['MixedPrefix','独立场景调度算法']
def line(z):
    return dict(color=colors[z],lw=1.35,ls=['-','--'][z],marker=['o','s'][z],ms=4.8,
                markeredgewidth=1,markerfacecolor=colors[z] if z==0 else 'white')
fig,axs=plt.subplots(2,2,figsize=(6.66,5.19))
fig.subplots_adjust(left=.09,right=.99,top=.862,bottom=.094,hspace=.49,wspace=.30)
handles=[(Patch(facecolor=c,edgecolor='#23272b',linewidth=.45,hatch=h),Line2D([],[],**line(z)))
         for z,(c,h) in enumerate(zip(colors,hatches))]
fig.legend(handles,names,handler_map={tuple:HandlerTuple(ndivide=None,pad=.23)},
           loc='upper center',bbox_to_anchor=(.52,1.006),ncol=2,fontsize=10.1,frameon=False,
           columnspacing=2.4,handlelength=3.1,handletextpad=.55)
titles=['(a) 求解率','(b) 系统总能耗','(c) 计算时间（全部任务流）','(d) 计算时间（共同求解的任务流）']
keys=['pct_','J_','cpu_','common_cpu_']
x=np.arange(len(levels))
for j,ax in enumerate(axs.flat):
    ax.set_axisbelow(True)
    ax.spines[['right','top']].set_visible(False)
    ax.set_xticks(x,levels)
    ax.set_xlim((-.52,6.52) if j<2 else (-.20,6.20))
    ax.set_xlabel('场景数量',labelpad=1.7)
    ax.set_title(titles[j],fontsize=10.2,pad=5)
    ax.grid(axis='y',color='#bbc3cd',lw=.43,linestyle=(0,(2,2)))
    for z,arm in enumerate(('a','b')):
        vals=[r[keys[j]+arm+('_ms' if j>1 else '')] for r in rows]
        if j<2:
            pos=x+(z-.5)*.35
            ax.bar(pos,vals,width=.329,facecolor=colors[z],edgecolor='#23272b',linewidth=.37,hatch=hatches[z],zorder=3)
            if j==0 and z==1:
                for xx,v in zip(pos,vals):
                    ax.text(xx,v+1.3,str(int(v)),va='bottom',ha='center',fontsize=8.3,bbox=dict(facecolor='white',edgecolor='none',pad=.15))
        else:
            ax.plot(x,vals,**line(z))
    if j==0:
        ax.set_ylim(0,107)
        ax.set_yticks(range(0,101,20))
        ax.set_ylabel('求解率（%）',labelpad=2)
    elif j==1:
        ax.set_ylim(0,104)
        ax.set_yticks(range(0,81,20))
        ax.set_ylabel('平均系统总能耗（J）',labelpad=2)
        for xx,r in zip(x,rows):
            ax.text(xx,97.0,f"{r['common']} 组",va='center',ha='center',fontsize=7.9)
    else:
        ax.set_ylim(0,640)
        ax.set_yticks(range(0,601,100))
        ax.set_ylabel('平均计算时间（ms）',labelpad=2)
for ext in (['pdf','png'] if opt.extras else ['pdf']):
    fig.savefig(out/('ch03_exp_joint.'+ext),metadata={'CreationDate':None} if ext=='pdf' else None,dpi=350,bbox_inches='tight',pad_inches=.045)
plt.close(fig)

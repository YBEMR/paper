"""Experiment 5. Run with --repo /path/to/paper or --data DIR containing
manifest.json and the pinned files under tables/ listed in this script. No solver needed.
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
parser.add_argument('--out',type=Path,default=Path.cwd())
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
from itertools import product
def table(name,sha):
    with data('tables/'+name+'.csv',sha).open(encoding='utf-8-sig') as fp:
        return list(csv.DictReader(fp))
rates=[128,144,160]
temps=[25,30,35,40]
arms=['Lean','Zhou','Li','CAuWS','Yao-GE']
names=['MixedPrefix','Zhou','Li','CAuWS','Yao']
A,B='Lean','R_Lean'
tags={(x['rate'],x['ambient'],x['pair']):x['tag'] for x in manifest['thermal']}
alls=set(tags.values())
assert len(tags)==len(alls)==600
d={x['tag']:x for x in table('temperature_paired','606dddcd3c224fdd5e73184b50317dcd1edcb66ef8376d49664511e44c0c50cd')}
assert set(d)==alls
heat={(x['rate'],x['ambient']):x for x in table('heat','392c972d92b45e0ea6b258f3826d47c35d6dd00f5d7195d3fdff3a8a59870c78') if x['A']==A and x['B']==B}
matched={int(x['ambient']):x for x in table('matched_heat','6701cf97a72de9e78f1101d8e45abafb5974fc37803868d64f98b9f233e51d22') if x['A']==A and x['B']==B}
inputs={x['tag']:x for x in table('inputs2','64e8f3e4ca9c59f8abe9478758908ce7164688bbfe13c11c0a0b2db8bc9d081a') if x['tag'] in alls}
five={x['arm']:x for x in table('five_way','6138b15d823977b4849f95cdbd30dbdb08e92f9a67b4fb423a22f9f92eaa38c6') if x['panel']=='thermal' and x['version']==A}
raw=data('tables/calls2.csv.xz','0eef230a2c27dbc02a8e5d96b2480a8d9e79998ba06890e1bb1a450751f08247')
with lzma.open(raw,'rt') as f:
    calls={(x['tag'],x['arm']):x for x in csv.DictReader(f) if x['tag'] in alls and x['arm'] in (A,B)}
assert len(calls)==1200
def ok(t,a):
    return (calls[t,a]['status'] if a in (A,B) else d[t][a+'_status'])=='ok'
def energy(t,a):
    assert ok(t,a)
    return float(calls[t,a]['J'] if a in (A,B) else d[t][a+'_J'])
for (r,c,i),t in tags.items():
    x=manifest['cases'][t]
    assert (int(d[t]['rate']),int(d[t]['ambient']),int(d[t]['classes']),int(d[t]['deadline_ms']),int(d[t]['scenes']))==(r,c,2,35,2)
    assert x['counts']==manifest['cases'][tags[r,35,i]]['counts'] and x['limit_C']==80
    assert inputs[t]['jobs']==inputs[tags[r,35,i]]['jobs']
    assert calls[t,A]['status']==d[t][A+'_status']
    if ok(t,A):assert abs(energy(t,A)-float(d[t][A+'_J']))<1e-8
    assert all(calls[t,A][k]==calls[t,B][k] for k in ('menu_hash','checks','seeds','tuned'))
    for a in [A,B]:
        if ok(t,a):assert float(calls[t,a]['upper_C'])<=80
# Archived five-way statistics apply only to the fixed set of five arms.
co5=[t for t in alls if all(ok(t,a) for a in arms)]
assert len(co5)==230
for a in arms:
    assert sum(ok(t,a) for t in alls)==int(five[a]['solved'])
    assert abs(fmean(energy(t,a) for t in co5)-float(five[a]['J']))<1e-8
def export(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def group(r,c):
    return [t for (rr,cc,i),t in tags.items() if r in ('all',rr) and c in ('all',cc)]
# Fig. 3-15. Use only the arms with positive success in that cell.
panels={}
report=[]
for r,c in product(rates,temps):
    ts=group(r,c)
    assert len(ts)==50
    active=[a for a in arms if any(ok(t,a) for t in ts)]
    co=[t for t in ts if all(ok(t,a) for a in active)]
    assert len(active)>=2 and co
    inlet={float(inputs[t]['inlet_C']) for t in ts}
    assert len(inlet)==1
    for a,name in zip(arms,names):
        solved=sum(ok(t,a) for t in ts)
        rec=dict(rate=r,ambient_C=c,inlet_C=next(iter(inlet)),algorithm=name,total=len(ts),solved=solved,
                 success_pct=100*solved/len(ts),n_arms=len(active),common=len(co),
                 mean_J=fmean(energy(t,a) for t in co) if solved else None)
        report.append(rec)
        panels[r,c,a]=rec
export('Fig3-15-data.csv',report)
# Fig. 3-16. Compare temperature correction with reference-power optimization.
def compare(ts,r,c,archive=None):
    co=[t for t in ts if ok(t,A) and ok(t,B)]
    diff=[energy(t,B)-energy(t,A) for t in co]
    result=dict(rate=r,ambient=c,n=len(ts),solved_a=sum(ok(t,A) for t in ts),solved_b=sum(ok(t,B) for t in ts),
        common=len(co),J_a=fmean(energy(t,A) for t in co),J_b=fmean(energy(t,B) for t in co),
        a_better=sum(v>1e-6 for v in diff),tie=sum(abs(v)<=1e-6 for v in diff),b_better=sum(v< -1e-6 for v in diff),
        saving_pct=fmean(100*(1-energy(t,A)/energy(t,B)) for t in co))
    if archive:
        for key in list(result)[2:-1]:
            assert abs(float(archive[key])-result[key])<1e-8,key
        assert abs(result['saving_pct']+float(archive['energy_delta_pct']))<1e-8
    return result
all_comparisons=[compare(group(r,c),r,c,heat[str(r),str(c)]) for r,c in product(['all']+rates,['all']+temps)]
export('Fig3-16-paired.csv',all_comparisons)
print(all_comparisons[0])
fixed=[(r,i) for r,i in product(rates,range(1,51)) if all(ok(tags[r,c,i],a) for c,a in product(temps,[A,B]))]
assert len(fixed)==111
pairs={}
for r,c in product(rates+['all'],temps):
    ts=[tags[rr,c,i] for rr,i in fixed if r in ('all',rr)]
    pairs[r,c]=compare(ts,r,c,matched[c] if r=='all' else None)
export('Fig3-16-fixed.csv',list(pairs.values()))
print([pairs[r,40]['n'] for r in rates])
print([pairs['all',c]['saving_pct'] for c in temps])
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
from matplotlib.ticker import FormatStrFormatter
def save(fig,num):
    for ext in ['pdf','png']:
        fig.savefig(out/(num+'.'+ext),metadata={'CreationDate':None} if ext=='pdf' else None,dpi=350,bbox_inches='tight',pad_inches=.05)
    plt.close(fig)
def style(ax):
    ax.spines[['right','top']].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis='y',color='#b9bfc7',lw=.43,linestyle=(0,(2,2)))
    ax.set_xlabel('环境温度（℃）',labelpad=1.65)
    ax.tick_params(pad=2)
colors=['#A23C39','#45749F','#5A8754','#BD8B34','#7B7298']
hatches=['','////','\\\\\\\\','...','xx']
fig,axes=plt.subplots(3,2,figsize=(6.62,6.94))
fig.subplots_adjust(left=.09,right=.992,top=.90,bottom=.07,wspace=.25,hspace=.61)
handles=[Patch(facecolor=f,edgecolor='#23272b',hatch=h,linewidth=.4,label=n)
         for f,h,n in zip(colors,hatches,names)]
handles.append(Line2D([],[],marker='x',color='#161616',markersize=4.8,markeredgewidth=1.15,linestyle='none',label='未获得可行方案'))
fig.legend(handles=handles,loc='upper center',bbox_to_anchor=(.508,1.006),frameon=False,
           ncol=6,fontsize=9.6,handlelength=1.35,handletextpad=.38,columnspacing=1.05)
x=np.arange(4)
for i,r in enumerate(rates):
    for j,key in enumerate(['mean_J','success_pct']):
        ax=axes[i,j]
        style(ax)
        ax.set_xticks(x,temps)
        ax.set_xlim(-.5,3.5)
        ax.set_ylim(0,107 if j else 48)
        ax.set_yticks(range(0,101,20) if j else range(0,41,10))
        ax.set_ylabel('求解率（%）' if j else '平均系统总能耗（J）',labelpad=2)
        label='求解率' if j else '系统总能耗'
        ax.set_title(f"({'abcdef'[2*i+j]}) {r} 请求/s 下的{label}",fontsize=10.0,pad=5)
        for z,arm in enumerate(arms):
            yy=np.array([panels[r,c,arm][key] for c in temps],dtype=float)
            valid=np.array([panels[r,c,arm]['solved']>0 for c in temps])
            xx=x+(z-2)*.168
            ax.bar(xx[valid],yy[valid],width=.157,color=colors[z],hatch=hatches[z],edgecolor='#24272b',linewidth=.36,zorder=3)
            ax.plot(xx[~valid],np.full((~valid).sum(),.042),transform=ax.get_xaxis_transform(),
                    marker='x',color='#161616',markersize=4.6,markeredgewidth=1.1,linestyle='none',zorder=5)
        if not j:
            for u,c in enumerate(temps):
                ax.text(u,44.35,f"{panels[r,c,A]['common']} 组",fontsize=8.35,ha='center',va='center',color='#272b32')
save(fig,'ch03_exp_ambient')
# Same 111 inputs at all temperatures. Overall is the mean of 111 per-flow ratios.
fig,ax=plt.subplots(figsize=(6.62,2.95))
fig.subplots_adjust(left=.123,right=.886,bottom=.17,top=.844)
style(ax)
ax.set_xlim(24.25,42.45)
ax.set_xticks(temps)
ax.set_ylabel('平均节能率（%）',labelpad=2.5)
ax.set_ylim(0,.405)
ax.set_yticks(np.arange(0,.41,.1))
ax.yaxis.set_major_formatter(FormatStrFormatter('%.1f'))
labels=['128 请求/s','144 请求/s','160 请求/s','总体均值']
for i,r in enumerate(rates+['all']):
    y=[pairs[r,c]['saving_pct'] for c in temps]
    col=['#A23C39','#45749F','#507d4c','#272b32'][i]
    ax.plot(temps,y,marker=['o','s','^','D'][i],ms=5.2,mew=1.05,ls=['-','--','-.',':'][i],
            mfc=col if i==0 else 'white',color=col,lw=1.35,label=labels[i])
    ax.text(40.47,y[-1],f'{y[-1]:.3f}%',color=col,va='center',ha='left',fontsize=9.2,bbox=dict(facecolor='white',edgecolor='none',pad=.3))
ax.legend(ncol=4,loc='lower center',bbox_to_anchor=(.50,1.005),frameon=False,fontsize=9.35,
          columnspacing=1.3,handlelength=1.95,handletextpad=.46)
save(fig,'ch03_exp_correction')

"""Figures 4-2 and 4-3. Only QLDP (Lean) and Full (F-QLDP, P-Full).
Source: YBEMR/paper @57076248093e2a010a6403d301235298b14e5001
        research/x1_ch4_ablation_20261229/tables/{paired,cells}.csv
Run from the repository root:
    python thesis/assets/ch04/plot_fqldp_scale.py --out thesis/build/exp1
Optional: --data DIR overrides the archived input table directory.
Requires Python 3.10+, numpy, matplotlib, fontTools, fontconfig,
Noto Serif CJK SC and a Latin serif font. No simulations are run.
"""
from pathlib import Path
import argparse, csv, hashlib, math, subprocess, tempfile
from statistics import fmean
from collections import Counter
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager

parser=argparse.ArgumentParser(description=__doc__)
archive = Path(__file__).resolve().parents[3] / 'research/x1_ch4_ablation_20261229/tables'
parser.add_argument('--data',type=Path,default=archive)
parser.add_argument('--out',type=Path,default=Path('thesis/build/exp1'))
opt=parser.parse_args()
out=opt.out
out.mkdir(exist_ok=True,parents=True)
def read_table(file,sha):
    path=opt.data/file
    if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
        raise ValueError("Unexpected revision of "+str(path))
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))
paired=read_table('paired.csv','bc4369297a0695c4a5ed0271a685091f8992e0fe598d547d78602365c9963989')
cells=read_table('cells.csv','38861d53d0c2ba0f9e388f3bcd2dbf24a65aabd61515bd67b3d80f17ac9de154')
assert len(paired)==len(set(r['tag'] for r in paired))==2600
arms=('QLDP','Full')
rates=list(range(80,161,16))
scenes=list(range(2,9))
keys=[(name,k,v) for name,k,x in [('rate',2,rates),('rate',4,rates),('scenes',2,scenes)] for v in x]
table={}
tags={name:set() for name in ('rate','scenes')}

def ok(r,arm):
    flag=r[arm+'_status']=='ok'
    assert flag==bool(r[arm+'_J'])
    return flag
def gap(r):
    return 100*(float(r['Full_J'])/float(r['QLDP_J'])-1)
def timing(rows):
    q,f=[fmean(float(r[a+'_cpu_ms']) for r in rows) for a in arms]
    return q,f,100*(1-f/q)
for name,k,v in keys:
    def match(r):
        return (int(r['classes'])==k and int(r['rate'])==(v if name=='rate' else 128)
            and int(r['scenes'])==(v if name=='scenes' else 2)
            and float(r['deadline_ms'])==35 and float(r['ambient_C'])==35)
    rows=[r for r in paired if r['group']=='fresh' and name in r['panels'].split('|') and match(r)]
    assert len(rows)==50 and {int(r['pair']) for r in rows}==set(range(1,51))
    tags[name].update(r['tag'] for r in rows)
    assert all(ok(r,'QLDP')==ok(r,'Full') for r in rows)
    common=[r for r in rows if all(ok(r,a) for a in arms)]
    assert len(common)==(24 if (name,k,v)==('rate',2,160) else 50)
    if len(common)<50:
        failed=[r for r in rows if not ok(r,'QLDP')]
        assert all(int(r['pool'])==0 for r in failed)
        for a in arms:
            assert Counter(r[a+'_status'] for r in failed)=={'proof':14,'empty':12}
        # Compare the same underlying task streams at both rates (Fig. 4-2c).
        ids = {r['pair'] for r in common}
        prev = [r for r in paired if r['group']=='fresh' and 'rate' in r['panels'].split('|')
                and int(r['classes'])==k and int(r['rate'])==144 and r['pair'] in ids]
        assert len(prev)==len(ids) and {r['pair'] for r in prev}==ids
        assert all(ok(r,a) for r in prev for a in arms)
        print('Paired means (ms) at rates 144 and 160:',len(common),timing(prev)[:2],timing(common)[:2])
    q,f,saved=timing(rows)
    deltas=[gap(r) for r in common]
    d=fmean(deltas)
    assert min(deltas)>=-1e-8
    if abs(d)<1e-10:
        assert all(r['Full_J']==r['QLDP_J'] for r in common)
        d=0.
    result={'panel':name,'classes':k,'rate':int(rows[0]['rate']),'scenes':int(rows[0]['scenes']),
            'n':len(rows),'common':len(common),'QLDP_ms':q,'F-QLDP_ms':f,'saved_pct':saved,
            'gap_pct':d,'changed_energy':sum(x>1e-8 for x in deltas)}
    for a,ms,label in zip(arms,(q,f),('QLDP','F-QLDP')):
        cell,=[r for r in cells if r['panel']==name and r['method']==a and match(r)]
        J=fmean(float(r[a+'_J']) for r in common)
        maps=sum(int(r['pool']) if a=='QLDP' else len(list(filter(None,r['selected'].split('|')))) for r in rows)
        evals=maps*(2 if a=='QLDP' else 1)
        for col,val in [('n',50),('ok',len(common)),('common',len(common)),('mean_cpu_ms',ms),
                        ('mean_J',J),('saved_pct',saved if a=='Full' else 0),
                        ('gap_pct',d if a=='Full' else 0),('maps',maps),('evals',evals)]:
            if not math.isclose(float(cell[col]),val,rel_tol=0,abs_tol=1e-7):
                raise ValueError((name,k,v,a,col,cell[col],val))
        result.update({label+'_J':J,label+'_optimizations':maps,label+'_evaluations':evals})
    table[name,k,v]=result
assert len(tags['rate'])==600 and len(tags['scenes'])==350
assert len(tags['rate'] & tags['scenes'])==50 and table['rate',2,128]['gap_pct']==table['scenes',2,2]['gap_pct']
for label,group in [('load',tags['rate']),('scenes',tags['scenes']),('distinct',tags['rate']|tags['scenes'])]:
    rows=[r for r in paired if r['tag'] in group]
    valid=[r for r in rows if all(ok(r,a) for a in arms)]
    print(label, len(rows),len(valid),timing(rows),fmean(map(gap,valid)),sum(gap(r)>1e-8 for r in valid))
    if label=='distinct':
        kept=[r for r in valid if r['QLDP_rank'] in r['selected'].split('|')]
        assert (len(rows),len(valid),len(kept))==(900,874,844)
        for r in valid:
            keep=r['QLDP_rank'] in r['selected'].split('|')
            assert (r['QLDP_J']==r['Full_J'])==keep
            assert (r['QLDP_rank']==r['Full_rank'])==keep
            assert keep or gap(r)>0
        print('Retained QLDP winning mapping',len(kept),'omitted',len(valid)-len(kept))
with (out/'experiment1.csv').open('w',encoding='utf-8',newline='') as fh:
    writer=csv.DictWriter(fh,fieldnames=list(next(iter(table.values()))))
    writer.writeheader()
    writer.writerows(table.values())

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


# Chapter 3, Figs. 3-11, 3-13 and 3-14: two series with a joint key.
# Energy = mean joules on the intersection of solved cases.
# CPU = mean time on all 50 cases, including unsuccessful searches.
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.legend_handler import HandlerTuple
colors=['#A23C39','#45749F']
hatches=['','////']
names=['QLDP','F-QLDP']
ink='#23272b'
def line(z):
    return dict(color=colors[z],lw=1.35,ls=['-','--'][z],marker=['o','s'][z],ms=4.8,
                markeredgewidth=1,markerfacecolor=colors[z] if z==0 else 'white')
def joint_legend(fig,center=.52):
    handles=[(Patch(facecolor=c,edgecolor=ink,linewidth=.45,hatch=h),Line2D([],[],**line(z)))
             for z,(c,h) in enumerate(zip(colors,hatches))]
    fig.legend(handles,names,handler_map={tuple:HandlerTuple(ndivide=None,pad=.23)},
               loc='upper center',bbox_to_anchor=(center,1.006),ncol=2,fontsize=10.1,frameon=False,
               columnspacing=2.4,handlelength=3.1,handletextpad=.55)
def panel(ax,data,xlabels,xtext,letter,qualifier,energy,top,step,n_y=None):
    x=np.arange(len(xlabels))
    ax.set_axisbelow(True)
    ax.spines[['right','top']].set_visible(False)
    ax.set_xticks(x,xlabels)
    pad=.535 if energy or xlabels==rates else .24
    ax.set_xlim(-pad,len(x)-1+pad)
    ax.set_xlabel(xtext,labelpad=1.7)
    variable='系统总能耗' if energy else '计算时间'
    ax.set_title(f'({letter}) {qualifier}{variable}',fontsize=10.3,pad=5)
    ax.grid(axis='y',color='#bbc3cd',lw=.43,linestyle=(0,(2,2)))
    ax.tick_params(pad=2)
    ax.set_ylim(0,top)
    ax.set_yticks(np.arange(0,(n_y-2 if energy else top+.01),step))
    ax.set_ylabel('平均系统总能耗（J）' if energy else '平均计算时间（ms）',labelpad=2)
    for z,name in enumerate(names):
        values=[r[name+('_J' if energy else '_ms')] for r in data]
        if energy:
            bars=ax.bar(x+(z-.5)*.35,values,width=.329,facecolor=colors[z],edgecolor=ink,
                        linewidth=.37,hatch=hatches[z],zorder=3)
            assert all(abs(b.get_height()-v)<1e-10 for b,v in zip(bars,values))
        else:
            ln,=ax.plot(x,values,**line(z))
            assert np.array_equal(ln.get_ydata(),values)
    if energy:
        for xx,r in zip(x,data):
            ax.text(xx,n_y,f"{r['common']} 组",va='center',ha='center',fontsize=8.0,color=ink)
def save(fig,name):
    for ext in ['pdf','png']:
        meta={'CreationDate':None,'Creator':'Matplotlib'} if ext=='pdf' else None
        fig.savefig(out/(name+'.'+ext),dpi=360,bbox_inches='tight',pad_inches=.045,metadata=meta)
    plt.close(fig)
fig,axs=plt.subplots(2,2,figsize=(6.66,5.19))
fig.subplots_adjust(left=.09,right=.99,top=.862,bottom=.094,hspace=.49,wspace=.30)
joint_legend(fig)
for j,k in enumerate([2,4]):
    args=([table['rate',k,r] for r in rates],rates,'请求速率（请求/s）')
    qualifier=('两类' if k==2 else '四类')+'任务的'
    panel(axs[0,j],*args,'ab'[j],qualifier,True,36,10,33.55)
    panel(axs[1,j],*args,'cd'[j],qualifier,False,800,200)
save(fig,'ch04_exp_load')

fig,axs=plt.subplots(1,2,figsize=(6.66,2.99))
fig.subplots_adjust(left=.09,right=.99,top=.76,bottom=.16,wspace=.335)
joint_legend(fig)
args=([table['scenes',2,s] for s in scenes],scenes,'场景数量')
panel(axs[0],*args,'a','',True,104,20,97)
panel(axs[1],*args,'b','',False,1300,300)
save(fig,'ch04_exp_scenes')

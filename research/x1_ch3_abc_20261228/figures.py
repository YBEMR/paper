"""Produce the paired timing figure using the summary of the verified measurements."""
import os,csv
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator
home=Path(__file__).resolve().parent
tab=Path(os.environ.get('TABLES',home/'tables'))
dst=Path(os.environ.get('IMAGES',home));dst.mkdir(exist_ok=True,parents=True)
cn=FontProperties(fname=os.environ.get('CJK_FONT','/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'))
with (tab/'panels.csv').open()as f:data={(z['panel'],z['arm']):z for z in csv.DictReader(f)}
plt.rcParams.update({'font.size':10.5,'font.family':'DejaVu Serif','axes.spines.right':False,
 'axes.spines.top':False,'axes.linewidth':.8,'xtick.direction':'in','ytick.direction':'in',
 'axes.labelpad':6,'legend.frameon':False,'axes.unicode_minus':False})
def v(a,key='cpu_ms',panel='all'):return float(data[panel,a][key])/1000
names=['MP','A','B','C']
blue='#325E80';red='#ae552c';light='#bbceda'
fig,(ax,bx)=plt.subplots(1,2,figsize=(9.0,3.5))
fig.subplots_adjust(left=.08,right=.978,top=.81,bottom=.19,wspace=.35)
for a in (ax,bx):
    a.set_axisbelow(True);a.grid(axis='y',linewidth=.55,color='#dfe2e5')
    a.set_ylabel('平均 CPU 时间（s）',fontproperties=cn,fontsize=11)
    a.yaxis.set_major_locator(MaxNLocator(nbins=5,steps=[1,2,2.5,5,10]))
dp=[v(a,'dp_ms')for a in names];other=[v(a,'other_ms')for a in names]
ax.bar(names,other,.59,color=light,label='其他阶段')
ax.bar(names,dp,.59,bottom=other,color=blue,label='频率与时序优化')
top=max(v(a) for a in names)
ax.set_ylim(0,top*1.19)
for i,a in enumerate(names):
    y=v(a);ax.text(i,y+top*.03,f'{y:.3f}',ha='center',fontsize=10)
ax.set_xlabel('（a）不同版本的求解时间',fontproperties=cn,fontsize=11)
ax.legend(loc='lower center',bbox_to_anchor=(.5,1.028),ncol=2,prop=cn,columnspacing=1.1,handlelength=1.6)
ns=list(range(2,9))
for a,lab,col,marker,ls in [('B','B（前缀最小值）',blue,'o','--'),('C','C（逐时刻遍历）',red,'s','-')]:
    ys=[v(a,panel='scenes_'+str(i))for i in ns]
    bx.plot(ns,ys,ls=ls,marker=marker,ms=5,lw=1.5,color=col,label=lab)
    for i in [0,6]:
        bx.annotate(f'{ys[i]:.2f}',(ns[i],ys[i]),xytext=(0,7),textcoords='offset points',ha='center',fontsize=9,color=col)
bx.set_xticks(ns);bx.set_xlim(1.46,8.54);bx.set_ylim(0,max(ys)*1.24)
bx.set_xlabel('（b）场景数量',fontproperties=cn,fontsize=11)
bx.legend(loc='lower center',bbox_to_anchor=(.5,1.028),prop=cn,ncol=2,columnspacing=1,handlelength=1.8,handletextpad=.3)
fig.savefig(dst/'timing.png',dpi=300)

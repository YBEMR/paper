"""Rebuild the two comparison plots from the verified tables."""
from pathlib import Path
import csv,os
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Patch
import numpy as np
root=Path(__file__).resolve().parent
out=Path(os.environ.get('IMAGES',root));out.mkdir(exist_ok=True,parents=True)
tab=Path(os.environ.get('TABLES',root/'tables'))
def load(name):
    with (tab/(name+'.csv')).open() as f:return list(csv.DictReader(f))
font=FontProperties(fname=os.environ.get('CJK_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'))
blue='#416991';teal='#087969';gray='#8091a0';ink='#17324b';paper='#eff4f6';orange='#ae552f'
mpl.rcParams.update({'text.color':ink,'xtick.color':ink,'ytick.color':ink,'axes.edgecolor':'#cbdae1',
    'axes.spines.left':False,'axes.spines.top':False,'axes.spines.right':False,'font.size':11})
def note(x,y,t,size=11,c=ink):fig.text(x,y,t,fontproperties=font,fontsize=size,color=c)
def sub(ax,title):ax.set_title(title,loc='left',fontproperties=font,fontsize=12,color=ink,pad=14)
def axes(ax,n):
    ax.set_ylim(n-.5,-.5);ax.set_yticks([]);ax.tick_params(length=0,pad=7)
    ax.grid(axis='x',color='#e1e8eb',linewidth=.8,zorder=0)
    ax.spines['bottom'].set_visible(False)
e=[r for r in load('energy')if r['panel']=='all']
fig,aa=plt.subplots(1,2,figsize=(12.5,5.2),gridspec_kw={'width_ratios':[1.4,1]})
fig.subplots_adjust(left=.17,right=.97,top=.73,bottom=.20,wspace=.2)
note(.035,.9,'三机制版保留了多少节能优势',19)
note(.035,.822,'每行使用两种本文算法与该文献算法共同求解的相同任务流，节能率为逐条节能百分比的平均值。',11,'#4d6275')
fig.legend([Patch(color=x)for x in (blue,teal)],['MixedPrefix','三机制版'],prop=font,loc='upper right',frameon=False,ncol=2,bbox_to_anchor=(.97,.97))
y=np.arange(len(e))
for ax in aa:axes(ax,len(e))
ax=aa[0];sub(ax,'相对各文献算法的节能率（%）')
ax.set_yticks(y,[r['reference']+'   ('+r['matched']+')' for r in e])
for dy,k,c in [(-.17,'mixed_saving_pct',blue),(.17,'fast_saving_pct',teal)]:
    vs=np.array([float(r[k])for r in e]);bars=ax.barh(y+dy,vs,.30,color=c,zorder=3)
    ax.bar_label(bars,fmt='%.2f',padding=4,fontsize=10)
ax.set_xlim(0,1.2*max(float(r['mixed_saving_pct'])for r in e))
ax=aa[1];sub(ax,'加速后节能率下降幅度（百分点）')
vs=np.array([float(r['loss_pp'])for r in e])
bars=ax.barh(y,vs,.43,color=orange,zorder=3);ax.set_xlim(0,max(vs)*1.31)
ax.bar_label(bars,fmt='%.3f',padding=4,fontsize=10)
note(.035,.055,'括号内为共同成功的输入数。下降幅度为加速前节能率减去加速后节能率，各行样本不同。',10,'#4d6275')
fig.savefig(out/'savings.png',dpi=170);plt.close(fig)
rows=load('summary');y=np.arange(len(rows))
fig,aa=plt.subplots(1,3,figsize=(13,5.5),gridspec_kw={'width_ratios':[1,1,1.14]})
fig.subplots_adjust(left=.147,right=.976,top=.72,bottom=.19,wspace=.2)
note(.035,.89,'六种算法在 1,850 组新输入上的表现',19)
note(.035,.807,'求解率和平均 CPU 时间覆盖全部输入，平均能耗使用六方共同成功的 '+rows[0]['common']+' 组任务流。',11,'#4d6275')
colors=[blue,teal]+[gray]*4
for i,(ax,label,field)in enumerate(zip(aa,['求解率（%）','平均能耗（J）','平均 CPU 时间（ms，对数刻度）'],['rate_pct','common_J','mean_cpu_ms'])):
    axes(ax,len(rows));sub(ax,label)
    if not i:ax.set_yticks(y,['MixedPrefix','三机制版','Zhou','Li','CAuWS','Yao-GE'],fontproperties=font)
    vs=np.array([float(r[field])for r in rows])
    if i<2:
        bars=ax.barh(y,vs,.54,color=colors,zorder=3)
        ax.bar_label(bars,fmt='%.2f',padding=3,fontsize=10)
        ax.set_xlim(0,max(vs)*1.26)
    else:
        ax.set_xscale('log')
        ax.set_xlim(100,190000)
        ax.set_xticks([100,1000,10000,100000],['100','1,000','10,000','100,000'],fontsize=9)
        ax.tick_params(which='minor',length=0)
        ax.scatter(vs,y,s=54,color=colors,zorder=3)
        for j,v in enumerate(vs):ax.text(v*1.24,j,f'{v:,.1f}',va='center',fontsize=10)
note(.035,.055,'右图用对数刻度展示耗时差距。时间包含未求解的调用，文献算法均为相同仿真平台上的适配实现。',10,'#4d6275')
fig.savefig(out/'comparison.png',dpi=170)

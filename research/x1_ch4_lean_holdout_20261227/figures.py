"""Two focused comparisons for the new holdout."""
import os,csv
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
import numpy as np
root=Path(__file__).resolve().parent
tab=Path(os.getenv('TABLES',root/'tables'))
out=Path(os.getenv('IMAGES',root))
out.mkdir(parents=True,exist_ok=True)
f=FontProperties(fname=os.getenv('CJK_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'))
with (tab/'panels.csv').open()as file:
    rows={(x['panel'],x['arm']):x for x in csv.DictReader(file)if x['ref']=='F4'}
c=['#52657b','#d37b2e','#007c76']
ink='#16354c'
names=['MixedPrefix','两机制版','三机制版（±2 档）']
arms=['F4','AS2','Freq2']
mpl.rcParams.update({'text.color':ink,'axes.edgecolor':'#bdc9d3','xtick.color':ink,'ytick.color':ink,
                     'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False})
fig,axes=plt.subplots(2,3,figsize=(14,7.15))
fig.subplots_adjust(top=.78,bottom=.18,left=.08,right=.984,wspace=.24,hspace=.52)
fig.text(.029,.92,'独立验证　短截止时间和高温下的调度表现',fontproperties=f,fontsize=19)
fig.legend([Patch(facecolor=x)for x in c],names,loc='upper right',bbox_to_anchor=(.986,.965),
           prop=f,ncol=3,frameon=False)
fig.text(.03,.858,'上排固定 128 请求/s、35 ℃，每档 100 组。下排固定 40 ℃、35 ms，每档 50 组，均为两类任务。',fontproperties=f,fontsize=11)
for i,levels in enumerate([[19,21,23,25,30,35],[128,144,160]]):
    keys=[('dl_'if i==0 else 'hot_')+str(s)for s in levels]
    for j,(label,field) in enumerate([('求解率（%）','rate_pct'),('平均能耗增幅（%）','gap_pct'),('平均 CPU 时间（ms）','cpu_ms')]):
        ax=axes[i,j];x=np.arange(len(keys));indices=[1,2]if j==1 else [0,1,2]
        if not i:ax.set_title(label,fontproperties=f,fontsize=13,pad=12)
        w=.81/len(indices)
        for a,k in enumerate(indices):
            vs=np.array([float(rows[key,arms[k]][field])if rows[key,arms[k]][field] else np.nan for key in keys])
            ax.bar(x+w*(a-(len(indices)-1)/2),vs,w*.93,color=c[k],zorder=3)
        if not j:ax.set_ylim(0,106);ax.set_yticks([0,25,50,75,100])
        else:ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.grid(axis='y',c='#e1e7ec',lw=.8,zorder=0)
        ax.axhline(0,c='#afbdc9',lw=.7)
        ax.set_xticks(x,levels);ax.tick_params(length=0,pad=5)
        ax.set_xlabel('相对截止时间（ms）'if i==0 else '请求速率（请求/s）',fontproperties=f,fontsize=10,labelpad=6)
fig.text(.03,.05,'能耗增幅以 MixedPrefix 为参照，在双方共同求解的任务流上逐条计算后取平均。CPU 时间包含未求解的输入。两行的纵轴刻度独立。',fontproperties=f,fontsize=10)
fig.savefig(out/'focus.png',dpi=165)

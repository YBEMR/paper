"""Recreate the comparison figures from the checked tables."""
from pathlib import Path
import csv,os
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator
import numpy as np
here=Path(__file__).resolve().parent
tables=Path(os.getenv('TABLES',here/'tables'))
images=Path(os.getenv('IMAGES',here))
images.mkdir(parents=True,exist_ok=True)
font=FontProperties(fname=os.getenv('CJK_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'))
navy='#17334c';gray='#526a80';blue='#316ca0';green='#08796d';orange='#ba4e27';light='#f1f5f7'
mpl.rcParams.update({'text.color':navy,'font.size':11,'axes.edgecolor':'#bbcbd5','xtick.color':gray,'ytick.color':navy,
                     'axes.spines.top':False,'axes.spines.left':False,'axes.spines.right':False})
def note(x,y,s,size=11,col=navy):
    fig.text(x,y,s,fontproperties=font,fontsize=size,color=col)
def load(name):
    with (tables/(name+'.csv')).open()as f:return list(csv.DictReader(f))
rows={(r['arm'],r['ref']):r for r in load('summary')}
def array(metric,ref='F4'):return np.array([float(rows[a,ref][metric])for a in arms])
arms=['F4','AS2','Freq1','Freq2','Time2','Time5','Window','WinTime2']
labels=['第三章 MixedPrefix','两机制版','频率邻域 ±1 档','频率邻域 ±2 档','时间抽样 0.2 ms','时间抽样 0.5 ms','双向时间窗','时间窗 + 0.2 ms']
ys=np.arange(len(arms))
fig,axs=plt.subplots(1,3,figsize=(13,6.25),gridspec_kw={'width_ratios':[1.2,1,.91]})
fig.subplots_adjust(left=.182,right=.985,top=.76,bottom=.15,wspace=.12)
note(.029,.905,'三种动态规划改进的求解时间与能耗',19)
note(.029,.84,'所有方案均实测 1,850 组任务流。能耗增幅以第三章 MixedPrefix 为参照，按共同求解的任务流等权平均。',11,gray)
for i,(ax,key,title,fmt,col) in enumerate(zip(axs,['cpu_ms','gap_pct','gt1'],['平均 CPU 时间（ms）','平均能耗增幅（%）','能耗增加超过 1%（组）'],['%.1f','%.3f','%.0f'],[green,blue,orange])):
    ax.set_title(title,loc='left',fontproperties=font,fontsize=12,color=navy,pad=11)
    vs=array(key);ax.set_xlim(0,max(vs)*1.28)
    ax.set_ylim(len(ys)-.5,-.5);ax.set_yticks(ys,labels if not i else ['']*len(ys),fontproperties=font)
    ax.spines['bottom'].set_visible(False);ax.tick_params(length=0,pad=10);ax.set_xticks([])
    ax.axhspan(-.5,1.5,color=light);ax.axhspan(3.5,5.5,color=light)
    bars=ax.barh(ys,vs,color=col,height=.51)
    ax.bar_label(bars,fmt=fmt,padding=4,fontsize=10)
note(.029,.055,'求解时间包含失败调用。能耗比较不计未求解的输入，需结合求解率及逐条漏解记录阅读。',10,gray)
fig.savefig(images/'cost_quality.png',dpi=160)
plt.close(fig)
arms=arms[2:];labels=labels[2:]; y=np.arange(len(arms))
fig,axs=plt.subplots(1,2,figsize=(12,5.3),gridspec_kw={'width_ratios':[1,1]})
fig.subplots_adjust(left=.184,right=.965,top=.74,bottom=.20,wspace=.24)
note(.029,.89,'候选状态减少多少，实际求解快多少',18)
note(.029,.815,'对照为未缩减动态规划状态的两机制版。左图按所有实际调频调用汇总，右图按全部输入统计。',11,gray)
for i,(ax,key,title,col) in enumerate(zip(axs,['states_cut_pct','cpu_saved_pct'],['候选状态数降幅（%）','相对两机制版的 CPU 时间降幅（%）'],[blue,green])):
    ax.set_title(title,loc='left',fontproperties=font,fontsize=12,color=navy,pad=10)
    vs=array(key,'AS2')
    ax.set_xlim(min(0,min(vs)*1.5)-max(vs)*.02,max(vs)*1.23)
    ax.set_ylim(len(y)-.5,-.5);ax.set_yticks(y,labels if not i else ['']*len(y),fontproperties=font)
    ax.tick_params(length=0,pad=8);ax.spines['bottom'].set_visible(False);ax.set_xticks([])
    ax.axhspan(1.5,3.5,color=light);ax.axvline(0,color='#b8c6d0',lw=.8)
    ax.barh(y,vs,color=col,height=.48)
    for j,v in enumerate(vs):
        ax.text(max(0,v)+max(vs)*.02,j,'%.2f'%v,va='center',fontsize=10)
note(.03,.065,'状态数按枚举的完成时刻与频率组合计数。负降幅表示时间增加。通用实现的额外开销与单独时间窗复测见报告。',10,gray)
fig.savefig(images/'state_savings.png',dpi=160)
plt.close(fig)

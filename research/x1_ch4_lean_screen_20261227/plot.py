"""Draw the two principal comparisons from summary.csv. Uses Noto Sans CJK."""
import csv,os
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator
import numpy as np
p=Path(__file__).resolve().parent
out=Path(os.environ.get('TABLES',p/'tables'))
with (out/'summary.csv').open() as f:
    dd={r['arm']:r for r in csv.DictReader(f)}
font=FontProperties(fname=os.getenv('CJK_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'))
ink='#163149';muted='#466078';teal='#00786e';blue='#366ea2';orange='#b64a12'
plt.rcParams.update({'font.size':11,'text.color':ink,'xtick.color':muted,'ytick.color':muted,'axes.spines.top':False,
                     'axes.spines.left':False,'axes.spines.right':False,'axes.edgecolor':'#bac6ce'})
fig,axes=plt.subplots(1,2,figsize=(12,5.65))
fig.subplots_adjust(left=.08,right=.975,top=.76,bottom=.21,wspace=.30)
def text(x,y,s,size=12,c=ink):
    fig.text(x,y,s,fontproperties=font,fontsize=size,color=c)
text(.028,.91,'设备映射保留数量对计算时间和能耗的影响',18)
text(.028,.84,'固定保留上限为 1 至 4 个。完整评价考察调频前后两类方案，选择性评价优先检验调频后方案。',11,muted)
def get(a,k):return float(dd[a][k])
for ax,title in zip(axes,['平均求解 CPU 时间（ms）','相对 MixedPrefix 的平均能耗增幅（%）']):
    ax.set_title(title,fontproperties=font,fontsize=13,loc='left',pad=10,color=ink)
    ax.grid(axis='y',color='#dbe6ec',lw=.8);ax.set_axisbelow(True)
    ax.set_xticks(range(1,5));ax.set_xlabel('设备映射数量上限',fontproperties=font,labelpad=6)
    ax.tick_params(axis='both',length=0,pad=6)
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.set_xlim(.45,4.55)
ax=axes[0]
x=np.arange(1,5)
for i,(a,col,title) in enumerate([('F',blue,'完整评价'),('S',teal,'选择性评价')]):
    bar=ax.bar(x+(i-.5)*.38,[get(a+str(n),'cpu_ms') for n in x],width=.35,color=col,label=title)
    ax.bar_label(bar,fmt='%.1f',padding=4,fontsize=9)
ax.set_ylim(0,get('F4','cpu_ms')*1.3)
ax.legend(loc='upper left',frameon=False,ncol=2,prop=font)
ax=axes[1]
y=[get('S'+str(n),'mean_gap_pct')for n in x]
ax.set_ylim(0,max(y)*1.25)
ax.plot(x,y,'o-',color=teal,lw=2.3,ms=7,clip_on=False)
for i,v in zip(x,y):ax.annotate('%.3f'%v,(i,v),xytext=(0,10),textcoords='offset points',ha='center',color=teal)
ax.text(.98,.94,'选择性评价',transform=ax.transAxes,ha='right',color=teal,fontproperties=font)
text(.028,.055,'计算时间含全部 1,850 组输入。能耗增幅仅统计各方法与同批 MixedPrefix 共同求解的任务流，按任务流等权平均。',10,muted)
fig.savefig(out.parent/'mapping.png',dpi=160)
plt.close(fig)
names=['F4','S4','S3','CS2','GS2','AS2','S2','S1']
labels=['MixedPrefix','4 个映射','3 个映射','两解接近','改善率终止','先试两个，有解即停','2 个映射','1 个映射']
fig,axes=plt.subplots(1,3,figsize=(12,6),gridspec_kw={'width_ratios':[1.3,1.1,1]})
fig.subplots_adjust(left=.18,right=.98,top=.77,bottom=.15,wspace=.19)
text(.032,.912,'平均节省的计算时间与个别任务流的能耗损失',18)
text(.032,.84,'基准为同批 MixedPrefix。其余各行均采用选择性电热评价，三种自适应方法从两个映射起步，最多考察四个。',11,muted)
for j,(ax,key,title,fmt) in enumerate(zip(axes,['cpu_saved_pct','mean_gap_pct','gt1'],['CPU 时间降幅（%）','平均能耗增幅（%）','能耗增加超过 1%（组）'],['%.1f','%.3f','%.0f'])):
    ax.spines['bottom'].set_visible(False)
    ax.set_title(title,fontproperties=font,fontsize=12,loc='left',pad=12)
    y=np.arange(len(names));vals=[get(a,key)for a in names]
    ax.set_xlim(0,1.29*max(vals))
    ax.set_ylim(len(names)-.5,-.5)
    ax.set_yticks(y,labels if j==0 else ['']*len(names),fontproperties=font)
    ax.set_xticks([]);ax.tick_params(length=0,pad=9)
    ax.axhspan(2.5,5.5,color='#f0f5f8')
    col=[teal,blue,orange][j]
    b=ax.barh(y,vals,height=.50,color=col)
    ax.bar_label(b,fmt=fmt,padding=5,fontsize=10)
text(.032,.052,'能耗只在两种算法都成功的输入上比较。固定少量映射可能漏解，需结合求解率和最大能耗增幅判断。',10,muted)
fig.savefig(out.parent/'tradeoff.png',dpi=160)

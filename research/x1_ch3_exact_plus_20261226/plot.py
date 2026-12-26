import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import S,read,root as P,out as T
OUT=Path(os.environ.get('PLUS_FIGURES',P/'figures'));OUT.mkdir(exist_ok=True,parents=True)
os.environ['MPLCONFIGDIR']=str(S/'mpl')
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm
from fontTools.ttLib import TTFont
from PIL import Image
for w in ('Regular','Bold'):
 f=S/('serif'+w+'.otf')
 if not f.exists():TTFont('/usr/share/fonts/opentype/noto/NotoSerifCJK-'+w+'.ttc',fontNumber=2).save(f)
 fm.fontManager.addfont(str(f))
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.7,'axes.spines.top':False,'axes.spines.right':False,'text.color':'#1D3448','axes.labelcolor':'#283F51','axes.edgecolor':'#5B7184','xtick.color':'#283F51','ytick.color':'#283F51','axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none','svg.hashsalt':'ExactPlus-D284','figure.facecolor':'white','hatch.linewidth':.65})

def save(fig,name):
    svg=OUT/(name+'.svg')
    fig.savefig(svg,metadata={'Date':None})
    svg.write_text('\n'.join(t.rstrip()for t in svg.read_text().splitlines())+'\n')
    png=OUT/(name+'.png');fig.savefig(png,dpi=210);plt.close(fig)

from matplotlib.lines import Line2D
from matplotlib.patches import Patch
navy='#19334D';teal='#00796E';amber='#BD6427';purple='#835796';blue='#496FAD';gray='#708599';light='#DAE4EB'
def title(fig,s,sub):
    fig.text(.032,.942,s,color=navy,weight='bold',fontsize=18,va='top')
    fig.text(.033,.942-.42/fig.get_figheight(),sub,fontsize=11,color='#486277',va='top')
def grid(ax):
    ax.grid(axis='y',color=light,lw=.7)
    ax.spines['left'].set_visible(False);ax.tick_params(axis='both',length=0,pad=5)
def foot(fig,s):fig.text(.033,.036,s,color='#486277',fontsize=10)
def val(r,key):return float(r[key]) if r[key] else np.nan
arms=['Exact','Hybrid','ExactPlus']
labels=['Exact','Hybrid','Exact+']
colors=[blue,amber,teal]
def legend(f,lab=labels,col=colors):
    f.legend(handles=[Patch(facecolor=c,label=a)for a,c in zip(lab,col)],ncol=len(lab),
             loc='center right',bbox_to_anchor=(.988,.942-.18/f.get_figheight()),handlelength=1.3,columnspacing=1.35)
def series(ax,x,ys,colors_=colors):
    for j,(y,c) in enumerate(zip(ys,colors_)):
        ax.plot(x,y,color=c,lw=2 if j==2 else 1.65,ls=['--','-.','-'][j],marker=['s','^','o'][j],
                ms=[7,6,4.4][j],mec='white',mew=.55)
def grouped(ax,x,ys,col=colors,fmt='.0f',numbers=True,top=None):
    w=.79/len(ys)
    hi=top or max(max(y)for y in ys)*1.17
    for idx,(y,c)in enumerate(zip(ys,col)):
        xx=x+(idx-(len(ys)-1)/2)*w
        ax.bar(xx,y,w*.91,color=c)
        if numbers:
            for i,v in zip(xx,y):ax.text(i,v+hi*.022,format(v,fmt),color=c,ha='center',fontsize=9.2)
    ax.set_ylim(0,hi)
def pane(a,lab,x,xt,xlab):
    grid(a);a.set_title(lab,fontsize=12,pad=12,weight='bold')
    a.set_xticks(x,xt);a.set_xlim(-.56,len(x)-.44);a.set_xlabel(xlab,labelpad=6)
def group(i):
    long=i==3;h=5.25 if long else 8.28
    f,axes=plt.subplots(1 if long else 2,3,figsize=(13.45,h),squeeze=False)
    f.subplots_adjust(left=.063,right=.979,top=1-1.62/h,bottom=.93/h,wspace=.25,hspace=.49)
    s=['','请求速率','相对截止时间','连续场景数'][i]
    sub=['','两个场景，截止时间 35 ms','两个场景，128 请求/s','两类任务，128 请求/s，截止时间 35 ms'][i]
    title(f,f'实验 {i}    {s}对三版算法的影响',sub+'。每档 50 个配对编号，环境温度 35 ℃。')
    legend(f)
    for row,k in enumerate([2] if long else [2,4]):
        R=[r for r in read(T/'levels.csv')if int(r['experiment'])==i and int(r['classes'])==k]
        levels=[r['level']for r in R if r['arm']=='Exact']
        n=[int(r['common'])for r in R if r['arm']=='Exact']
        x=np.arange(len(n))
        for j,(field,lab) in enumerate([('solved','求解数（共 50 条）'),('mean_mJ_req','共同解每请求能耗（mJ）'),('CPU_ms','全输入平均 CPU 时间（ms）')]):
            a=axes[row,j]
            pane(a,(('两类任务'if k==2 else '四类任务')+'  ·  ' if j==0 else '')+lab,x,levels,['','请求速率（请求/s）','截止时间（ms）','场景数'][i])
            ys=[[val(r,field)for r in R if r['arm']==arm]for arm in arms]
            if j==0:grouped(a,x,ys,top=58)
            elif j==1:
                grouped(a,x,ys,numbers=False,top=max(max(y)for y in ys)*1.19)
                for t,v in zip(x,n):a.text(t,.921,'n='+str(v),transform=a.get_xaxis_transform(),ha='center',color=gray,fontsize=9)
            else:
                series(a,x,ys);a.set_ylim(0,max(max(y)for y in ys)*1.15)
    foot(f,'能耗按每档三版都成功的 n 条任务计算。CPU 时间包含失败调用。每档沿用同一批配比编号。')
    save(f,['','01_rate','02_deadline','03_scenes'][i])
def triptych(heading,sub):
    f,ax=plt.subplots(1,3,figsize=(13.3,5.12))
    f.subplots_adjust(left=.059,right=.977,bottom=.206,top=.69,wspace=.27)
    title(f,heading,sub)
    return f,ax
def joint():
    f,ax=triptych('实验 4    跨场景联合选择的效果','采用 Exact+ 候选。独立版按本场景首选直接拼接，仍需通过完整时序和温度检验。')
    cols=[gray,teal];legend(f,['独立选择','联合调度'],cols)
    q=[r for r in read(T/'joint.csv')if r['A']=='ExactPlus'and r['scenes']!='all']
    x=np.arange(len(q))
    for j,lab in enumerate(['每档求解数（共 50 条）','联合调度平均节能率（%）','全输入平均 CPU 时间（ms）']):
        pane(ax[j],lab,x,[r['scenes']for r in q],'场景数')
    grouped(ax[0],x,[[val(r,'solved_'+c)for r in q]for c in 'BA'],cols,top=58)
    grouped(ax[1],x,[[val(r,'saving_A_pct')for r in q]],[teal],'.2f')
    times=[[val(r,'CPU_'+c+'_ms')for r in q]for c in 'BA']
    series(ax[2],x,times,cols);ax[2].set_ylim(0,np.max(times)*1.14)
    foot(f,'每秒 128 个请求，截止时间 35 ms。节能率只在该档双方都成功的输入上逐条计算后取平均。两种方法的候选检查次数不同。')
    save(f,'04_joint')
def heat():
    f,ax=triptych('实验 5    温度修正对调度结果的影响','两场景，两类任务。各温度均测试 128、144、160 请求/s，每个负载 50 条。两版都执行连续验温。')
    cols=[amber,teal];legend(f,['参考功耗版','Exact+'],cols)
    q=[r for r in read(T/'heat.csv')if r['A']=='ExactPlus'and r['rate']=='all'and r['ambient']!='all']
    co=[r for r in read(T/'heat_matched.csv')if r['A']=='ExactPlus']
    x=np.arange(len(q))
    for j,lab in enumerate(['每档求解数（共 150 条）','固定共同解的平均节能率（%）']):
        pane(ax[j],lab,x,[r['ambient']for r in q],'环境温度（℃）')
    grouped(ax[0],x,[[val(r,'solved_'+c)for r in q]for c in 'BA'],cols,top=153)
    grouped(ax[1],x,[[val(r,'saving_A_pct')for r in co]],[teal],'.3f')
    grid(ax[2]);ax[2].set_title('示例任务的最高节点温度（℃）',fontsize=12,weight='bold',pad=12)
    for a,c,style in zip(['PReference','ExactPlus'],cols,['--','-']):
        r=[z for z in read(T/'traces.csv')if z['tag']=='H144_40_01'and z['arm']==a]
        ax[2].plot([val(t,'ms')/1000 for t in r],[val(t,'hot_C')for t in r],color=c,lw=1.55,linestyle=style)
    ax[2].axvline(1,ls=':',color=gray);ax[2].set_xlim(0,2.04);ax[2].set_xlabel('时间（s）',labelpad=6)
    foot(f,'中图固定采用全部版本和对照在四档均成功的 '+co[0]['common']+' 组任务。右图取 40 ℃、144 请求/s 下编号 01 的任务，每 10 ms 采样，仅供展示。')
    save(f,'05_heat')
def review():
    f,ax=triptych('三版对比    紧截止时间与长序列','左图使用主实验的已知可行输入。中图和右图分别取两类任务，保持每秒 128 个请求。')
    legend(f)
    r=read(T/'recovery.csv')
    gained=[sum(q[a]=='ok' for q in r)for a in arms]
    lost=[sum(q[a]!='ok'and q['Exact']=='ok'for q in read(T/'failures.csv'))for a in arms]
    x=np.arange(2)
    pane(ax[0],'主实验的新增解与丢解（条）',x,['找回原漏解','丢掉原有解'],'以原版 Exact 为基准')
    grouped(ax[0],x,[[g,l]for g,l in zip(gained[1:],lost[1:])],colors[1:],top=55)
    for j,(idx,levels,lab,xlab)in enumerate([(2,['19','21','23','25'],'两场景下的求解数','截止时间（ms）'),(3,['5','6','7','8'],'35 ms 下的求解数','场景数')],1):
        rows=[z for z in read(T/'levels.csv')if int(z['experiment'])==idx and z['classes']=='2' and z['level']in levels]
        x=np.arange(len(levels));pane(ax[j],lab,x,levels,xlab)
        grouped(ax[j],x,[[val(z,'solved')for z in rows if z['arm']==a]for a in arms],top=58)
    foot(f,'主实验共 1,400 个不同输入，原版有 53 条已确认漏解。中、右图每档各 50 条，沿用相同配比编号。')
    save(f,'06_compare')
for idx in (1,2,3):group(idx)
joint();heat();review()

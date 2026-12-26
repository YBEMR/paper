import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import S,read,P,T
OUT=Path(os.environ.get('EF_FIGURES',P/'figures'));OUT.mkdir(exist_ok=True,parents=True)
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
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.7,'axes.spines.top':False,'axes.spines.right':False,'text.color':'#1D3448','axes.labelcolor':'#283F51','axes.edgecolor':'#5B7184','xtick.color':'#283F51','ytick.color':'#283F51','axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none','svg.hashsalt':'Exact-Five','figure.facecolor':'white','hatch.linewidth':.65})

def save(fig,name):
    svg=OUT/(name+'.svg')
    fig.savefig(svg,metadata={'Date':None})
    svg.write_text('\n'.join(t.rstrip()for t in svg.read_text().splitlines())+'\n')
    png=OUT/(name+'.png');fig.savefig(png,dpi=210);plt.close(fig)

from matplotlib.lines import Line2D
from matplotlib.patches import Patch
navy='#19334D';teal='#00796E';amber='#BD6427';purple='#835796';blue='#496FAD';gray='#708599';light='#DAE4EB'
lit=['Exact','Zhou','Li','CAuWS','Yao-GE']
colors=[teal,blue,amber,purple,gray]
def title(fig,s,sub):
    fig.text(.032,.942,s,color=navy,weight='bold',fontsize=18,va='top')
    fig.text(.033,.942-.42/fig.get_figheight(),sub,fontsize=11,color='#486277',va='top')
def grid(ax):
    ax.grid(axis='y',color=light,lw=.7)
    ax.spines['left'].set_visible(False);ax.tick_params(axis='both',length=0,pad=5)
def foot(fig,s):fig.text(.033,.036,s,color='#486277',fontsize=10)
def val(r,key):return float(r[key]) if r[key] else np.nan
def lines(ax,x,sets,ar):
    for i in reversed(range(len(sets))):
        y=sets[i]
        ax.plot(x,y,marker=['o','s','^','D','v'][i],color=ar[i],ms=5.6,lw=2.25 if i==0 else 1.5,
           markeredgecolor='white',markeredgewidth=.45,linestyle=['-','--','-.','-',':'][i])
def group(i):
    long=i==3;h=5.35 if long else 8.35
    fig,axes=plt.subplots(1 if long else 2,3,figsize=(13,h),squeeze=False)
    fig.subplots_adjust(left=.069,right=.975,top=1-1.64/h,bottom=.90/h,wspace=.31,hspace=.45)
    d=[None,'每秒请求数','相对截止时间（ms）','场景数'][i]
    s=[None,'请求速率','相对截止时间','连续场景数'][i]
    sub=[None,'2 个场景，截止时间 35 ms','2 个场景，每秒 128 个请求','两类任务，每秒 128 个请求，截止时间 35 ms'][i]
    title(fig,f'实验 {i}    {s}对调度结果的影响',sub+'。每档 50 个配对编号，环境温度 35 ℃。')
    fig.legend(handles=[Patch(facecolor=c,label=a)for c,a in zip(colors,lit)],ncol=5,loc='center right',bbox_to_anchor=(.985,.942-.14/h),handlelength=1.35,columnspacing=1.4)
    for row,k in enumerate([2] if long else [2,4]):
        R=[r for r in read(T/'curves.csv')if int(r['experiment'])==i and int(r['classes'])==k]
        levels=[int(r['level'])for r in R if r['arm']=='Exact']
        n=[int(r['common'])for r in R if r['arm']=='Exact']
        x=np.arange(len(levels))
        for col,(metric,lab) in enumerate([('pct','求解率（%）'),('mean_mJ_req','每请求能耗（mJ）'),('CPU_ms','平均 CPU 时间（ms，对数轴）')]):
            ax=axes[row,col];grid(ax)
            ax.set_title(('两类任务' if k==2 else '四类任务')+'  ·  '+lab if not col else lab,fontsize=12,weight='bold',pad=12)
            sets=[[val(r,metric)for r in R if r['arm']==a]for a in lit]
            if col==0:
                for j,y in enumerate(sets):ax.bar(x+(j-2)*.165,y,.15,color=colors[j])
                ax.set_ylim(0,104);ax.set_yticks([0,25,50,75,100])
            else:
                lines(ax,x,sets,colors)
                if col==2:ax.set_yscale('log')
                if col==1:
                    ax.set_ylim(0,np.nanmax(sets)*1.17)
                    for m,c in zip(x,n):ax.text(m,.047,f'n={c}',color=gray,ha='center',transform=ax.get_xaxis_transform(),fontsize=8.8)
            ax.set_xlim(-.55,len(levels)-.45);ax.set_xticks(x,levels);ax.set_xlabel(d,labelpad=5)
    foot(fig,'能耗只比较该档五方共同解，n 为共同解数，n=0 时不画能耗。CPU 均值包含失败调用，四种文献适配算法沿用既有计时。')
    save(fig,['','01_rate','02_deadline','03_scenes'][i])
def joint():
    R=read(T/'joint.csv')[:-1];x=np.arange(2,9)
    f,axs=plt.subplots(1,3,figsize=(13,5.1))
    f.subplots_adjust(left=.062,right=.977,top=.705,bottom=.19,wspace=.30)
    title(f,'实验 4    联合调度在 350 条输入上多解出 186 条','独立版每段只选本段首选方案。两版拼接后都要通过全程时序与温度检查。')
    f.legend(handles=[Patch(facecolor=c,label=a)for a,c in zip(['Exact 联合调度','独立场景调度'],[teal,gray])],ncol=2,loc='center right',bbox_to_anchor=(.976,.885))
    for i,(ax,lab)in enumerate(zip(axs,['每档求解数（共 50 条）','共同解上 Exact 平均节能率（%）','平均 CPU 时间（ms）'])):
        grid(ax);ax.set_xticks(x);ax.set_xlabel('场景数',labelpad=6);ax.set_title(lab,fontsize=12,pad=11,weight='bold')
        if i==1:
            y=[val(r,'saving_A_pct')for r in R]
            ax.bar(x,y,.59,color=teal)
            for t,v in zip(x,y):ax.text(t,v+.01,f'{v:.2f}',ha='center',fontsize=9)
            ax.set_ylim(0,.40)
        else:
            keys=['solved_A','solved_B'] if i==0 else ['CPU_A_ms','CPU_B_ms']
            for j,key in enumerate(keys):
                y=[val(r,key)for r in R];c=[teal,gray][j]
                if i==2:ax.plot(x,y,color=c,lw=2.3,marker='os'[j])
                else:
                    xx=x+(j-.5)*.4
                    ax.bar(xx,y,width=.375,color=c)
                    for t,v in zip(xx,y):ax.text(t,v+1.4,str(int(v)),color=c,ha='center',fontsize=9.5)
            ax.set_ylim(0,58 if not i else 920)
    foot(f,'两类任务，128 请求/s，截止时间 35 ms。共同解共 161 条。独立版和联合版检查的组合数量不同，时间均值包含失败调用。')
    save(f,'04_joint')
def heat():
    R=[r for r in read(T/'heat.csv') if r['rate']=='all' and r['ambient']!='all']
    fixed=read(T/'heat_matched.csv')
    f,axs=plt.subplots(1,3,figsize=(13.1,5.15))
    f.subplots_adjust(left=.063,right=.975,top=.71,bottom=.20,wspace=.34)
    title(f,'实验 5    温度修正的收益随环境温度上升','每个温度下测试 128、144、160 请求/s，各 50 条。两版均执行连续验温，温限为 80 ℃。')
    f.legend(handles=[Patch(facecolor=c,label=a)for a,c in zip(['Exact','参考功耗版'],[teal,amber])],ncol=2,loc='center right',bbox_to_anchor=(.97,.88))
    for i,(ax,lab)in enumerate(zip(axs,['每档求解数（共 150 条）','固定共同解的平均节能率（%）','示例任务最高节点温度（℃）'])):
        grid(ax);ax.set_title(lab,fontsize=12,pad=11,weight='bold')
        x=np.arange(4)
        if i<2:ax.set_xticks(x,[25,30,35,40]);ax.set_xlabel('环境温度（℃）',labelpad=6)
        if i==0:
            for j,key in enumerate(['solved_A','solved_B']):
                y=[val(r,key)for r in R];c=[teal,amber][j];xx=x+(j-.5)*.38
                ax.bar(xx,y,width=.36,color=c)
                for t,v in zip(xx,y):ax.text(t,v+3,str(int(v)),color=c,ha='center',fontsize=10)
            ax.set_ylim(0,150)
        if i==1:
            y=[val(r,'saving_A_pct') for r in fixed]
            ax.bar(x,y,.55,color=teal)
            for t,v in zip(x,y):ax.text(t,v+.009,f'{v:.3f}',ha='center')
            ax.set_ylim(0,.3)
        if i==2:
            for a,c in zip(['Exact','Reference'],[teal,amber]):
                q=[r for r in read(T/'traces.csv')if r['tag']=='H144_40_01' and r['arm']==a]
                ax.plot([val(r,'ms')/1000 for r in q],[val(r,'hot_C')for r in q],color=c,lw=1.6,ls='--'if a=='Reference'else '-')
            ax.set_xlabel('时间（s）',labelpad=6);ax.axvline(1,ls=':',color=gray);ax.set_xlim(0,2.04)
    foot(f,'中图取两版在四档均解出的 111 组任务。右图用 40 ℃、144 请求/s 下编号 01 的轨迹，每 10 ms 取样，供展示使用。')
    save(f,'05_heat')
def review():
    f,axes=plt.subplots(1,3,figsize=(12.8,5.35),gridspec_kw={'width_ratios':[1.08,1,1]})
    f.subplots_adjust(left=.066,right=.98,top=.69,bottom=.21,wspace=.30)
    title(f,'复查    原版 Exact 在什么情况下会漏解','中图和右图均为两类任务、每秒 128 个请求，每档 50 组配比。')
    colors2=[teal,blue,amber]
    f.legend(handles=[Patch(facecolor=c,label=a)for c,a in zip(colors2,['Exact','Unified','中间 16 条、末段 1 条'])],ncol=3,loc='center right',bbox_to_anchor=(.98,.886))
    for i,ax in enumerate(axes):
        grid(ax);ax.set_title(['原版少解的 53 条已知可行输入','主实验的求解数','事后新抽样的求解数'][i],fontsize=12,weight='bold',pad=13)
        if i==0:
            r=[z for z in read(T/'failures.csv')if z['result']=='miss']
            vals=[sum(z['stage']==s for z in r)for s in ['empty','timing']]
            ax.bar([0,1],vals,.54,color=[teal,gray])
            for x,v in enumerate(vals):ax.text(x,v+1.3,f'{v} 条',ha='center',weight='bold')
            ax.set_xticks([0,1],['场景内无候选','组合时序未通过']);ax.set_ylim(0,55)
        else:
            r=read(T/('version_levels.csv'if i==1 else 'focus.csv'))
            if i==1:r=[z for z in r if z['experiment']=='2'and z['classes']=='2'and z['level']in ('21','23','25')]
            for j,a in enumerate(['Exact','Unified','End1']):
                q=[int(z['solved_A' if not j else 'solved_B'])for z in r if z['B']==('Unified'if j<2 else 'End1')]
                xx=np.arange(3)+(j-1)*.255
                ax.bar(xx,q,width=.232,color=colors2[j])
                for t,v in zip(xx,q):ax.text(t,v+1,f'{v}',color=colors2[j],ha='center',fontsize=10)
            ax.set_xticks([0,1,2],['21','23','25']);ax.set_xlabel('截止时间（ms）',labelpad=4);ax.set_ylim(0,56)
    foot(f,'左图统计主实验全部确认漏解。右图使用新配比，34 条新增解都来自原版在某段未生成候选的输入。定向复查单列，不计入主实验。')
    save(f,'06_review')
for i in [1,2,3]:group(i)
joint();heat();review()

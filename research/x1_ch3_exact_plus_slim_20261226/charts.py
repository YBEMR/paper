import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec import S,read,root as P,out as T
OUT=Path(os.environ.get('SLIM_FIGURES',P/'figures'));OUT.mkdir(exist_ok=True,parents=True)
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
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.7,'axes.spines.top':False,'axes.spines.right':False,'text.color':'#1D3448','axes.labelcolor':'#283F51','axes.edgecolor':'#5B7184','xtick.color':'#283F51','ytick.color':'#283F51','axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none','svg.hashsalt':'ExactPlus-D285','figure.facecolor':'white','hatch.linewidth':.65})

def save(fig,name):
    svg=OUT/(name+'.svg')
    fig.savefig(svg,metadata={'Date':None})
    svg.write_text('\n'.join(t.rstrip()for t in svg.read_text().splitlines())+'\n')
    png=OUT/(name+'.png');fig.savefig(png,dpi=185);plt.close(fig)

from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import matplotlib.colors as mc
import matplotlib.patches as patches
navy='#16334B';teal='#007C72';amber='#B65927';blue='#336AA2';gray='#506980';muted='#D9E5E9'
def val(r,k):
    return float(r[k]) if r[k] else np.nan
titles={
 'ExactPlus':'Exact+　基线','Energy':'Energy　按能耗选','Four':'Four　直接取四个','Two':'Two　直接取两个','One':'One　直接取一个',
 'Plain':'Plain　逐层只看分数','Local':'Local　复用局部能耗','Init':'Init　入口温度',
 'Final':'Final　只评调频后解',
 'Short':'Short　复用＋入口','Twin':'Twin　Short 取两个','Quota':'Quota　两种代表配额',
 'Lean':'Lean　代表配额＋Short','Bare':'Bare　Lean 只评终解','Lean2':'Lean2　Lean 取两个','Prefix':'Prefix　直接分配',
 'Direct':'Direct　直接分配＋Short','NoDP':'NoDP　取消调频'}
def load(name):return read(T/(name+'.csv'))
def color(a):
    if a not in titles:return gray
    if a=='ExactPlus':return navy
    if a in ('Local','Short','Lean','Twin','Lean2','Final','Bare'):return teal
    return blue
def panel(s):
    return {r['A']:r for r in load('versions')if r['panel']==s}
catalog=panel('main')
methods=[a for a in titles if a in catalog]
lit=['Zhou','Li','CAuWS','Yao-GE']
def heading(f,title,sub,foot):
    h=f.get_figheight()
    f.text(.032,1-.30/h,title,color=navy,fontsize=19,weight='bold',va='top')
    f.text(.033,1-.76/h,sub,fontsize=11,color=gray,va='top')
    f.text(.033,.25/h,foot,fontsize=10,color=gray,va='bottom')
def grid(ax,n,show=True):
    ax.set_ylim(n-.45,-.62);ax.set_yticks(range(n))
    for y in range(n):
        if y%2==0:ax.axhspan(y-.5,y+.5,color='#F1F6F8',zorder=-5,lw=0)
    for spine in ax.spines.values():spine.set_visible(False)
    ax.tick_params(length=0,pad=5)
    ax.tick_params(axis='y',labelleft=show)
def labels(ax,rows):
    ax.set_yticks(range(len(rows)),[titles.get(a,a)for a in rows],fontsize=10.5)
    for tick,a in zip(ax.get_yticklabels(),rows):tick.set_color(color(a))
def compare():
    f,axes=plt.subplots(1,3,figsize=(13.7,10.1))
    f.subplots_adjust(left=.238,right=.945,top=.795,bottom=.114,wspace=.24)
    heading(f,'精简机制的得失　主实验 1,400 条','各方案与本批 Exact+ 配对。左图标注净增解数，中图标注逐条相对能耗变化，右图为所有输入的平均 CPU 时间。',
          '能耗负值表示节能，仅统计双方共同成功的输入。净增解数和能耗变化使用对称对数坐标，便于观察接近零的差异。')
    for j,(k,lab)in enumerate([('net','相对基线多解的条数'),('energy_delta_pct','能耗变化（%）'),('cpu_a_ms','计算时间（ms）')]):
        ax=axes[j];grid(ax,len(methods),not j)
        if not j:labels(ax,methods)
        ax.set_title(lab,pad=12,fontsize=12.5,weight='bold')
        ax.grid(axis='x',lw=.7,color=muted)
        if j!=2:
            ax.set_xscale('symlog',linthresh=[2,.025][j],linscale=.8)
            ticks=[-100,-10,-2,0,2,10]if not j else [-.1,-.02,0,.1,1,5]
            ax.set_xticks(ticks, [str(t).replace('-','−')for t in ticks],fontsize=9.5)
            ax.set_xlim(*[(-450,40),(-.56,14)][j]);ax.axvline(0,color=gray,lw=.85)
        else:ax.set_xlim(0,max(val(catalog[a],k)for a in methods)*1.21)
        for i,a in enumerate(methods):
            v=val(catalog[a],k);c=color(a)
            if j<2 and i>0:c=[teal,amber][int(v>0)if j else int(v<0)] if v!=0 else gray
            ax.plot([0,v],[i,i],color=c,lw=2.1,solid_capstyle='round')
            ax.scatter([v],[i],s=28,color=c,zorder=5)
            t=(f'{v:+.0f}'if j==0 else f'{v:+.3f}'if j==1 else f'{v:.0f}')if v!=0 else '0'
            ax.annotate(t,(v,i),xytext=(6,0),textcoords='offset points',fontsize=9.4,color=c,va='center',
                 bbox=dict(facecolor='white',edgecolor='none',pad=.2,alpha=.87))
    save(f,'00_tradeoffs')
def tone(signed):
    u=np.clip(abs(signed),0,1)
    if signed<0:col='#B95725'
    else:col='#00796C'
    rgb=(1-u)*np.array(mc.to_rgb('#F1F5F7'))+u*np.array(mc.to_rgb(col))
    return rgb,'white' if u>.6 else navy
def heatmap(name,title,sub,foot,columns,rows,values,highlight,right,cols,split=None):
    h=1.98+.365*len(rows)+.55
    f=plt.figure(figsize=(14.45,h))
    heading(f,title,sub,foot)
    left=.207;bottom=.79/h
    ax=f.add_axes((left,bottom,.761,1-bottom-1.64/h))
    w=len(columns);extra=sum(b for _,b in cols)
    ax.set_xlim(0,w+.38+extra);ax.set_ylim(len(rows)-.47,-.52)
    ax.set_xticks([j+.5 for j in range(w)],columns,fontsize=10.5)
    labels(ax,rows);ax.tick_params(length=0,pad=8)
    for side in ax.spines.values():side.set_visible(False)
    ax.xaxis.tick_top()
    for i,a in enumerate(rows):
        for j,x in enumerate(values[a]):
            bg,fg=tone(highlight(a,j,x));ax.add_patch(patches.Rectangle((j+.012,i-.478),.976,.954,facecolor=bg,edgecolor='none'))
            ax.text(j+.5,i,x,ha='center',va='center',color=fg,fontsize=10.5)
        tx=w+.38
        for j,(label,b)in enumerate(cols):
            if i==0:ax.text(tx+b/2,-.98,label,ha='center',va='center',fontsize=10.3,color=navy)
            ax.text(tx+b/2,i,right[a][j],ha='center',va='center',fontsize=10.4,color=color(a),weight='bold'if j==0 else 'normal')
            tx+=b
    for pos in [len(methods),1]:
        if pos<len(rows):ax.axhline(pos-.5,c=navy,lw=1.1)
    if split:ax.axvline(split,c='white',lw=4)
    save(f,name)
def mainfig(k):
    keys=['','rate','deadline','scenes','','ambient']
    g=keys[k];subgroup='thermal'if k==5 else g
    r=[z for z in load('levels')if z['axis']==g]
    order=sorted({(int(z['classes']),int(z['level']))for z in r})
    d={(z['arm'],int(z['classes']),int(z['level'])):int(z['solved'])for z in r}
    overall={v['arm']:v for v in load('all_common')if v['panel']==subgroup}
    aa=[a for a in methods+lit if a in overall]
    if not aa:return
    n=int(r[0]['n']);v={a:[str(d[a,m,l])for m,l in order]for a in aa}
    labels=[str(z[1])for z in order]
    co=overall['ExactPlus']['common']
    side={a:[f"{val(overall[a],'pct'):.2f}%",f"{val(overall[a],'J'):.3f}",f"{val(overall[a],'cpu_ms'):,.0f}"]for a in aa}
    unit='每档 '+str(n)+' 条。'
    label=['','请求速率（请求/s）','相对截止时间（ms）','连续场景数','','环境温度（℃）'][k]
    sub=['','前六列为两类任务，后六列为四类任务。固定两个场景、35 ms。','前六列为两类任务，后六列为四类任务。固定两个场景、128 请求/s。',
         '两类任务，每秒 128 个请求，截止时间 35 ms。','','两类任务、两个场景。各温度均含每秒 128、144、160 个请求三档。'][k]
    foot=f'各单元格为求解数，颜色越深表示求解越多。三列汇总覆盖该组全部档位，能耗取这 {len(aa)} 种方法共同成功的 {co} 条。CPU 为跨批计时，含失败。'
    if k==5 and all(d[a,m,l]>0 for a in aa for m,l in order if l!=40) and any(d[a,m,40]==0 for a in aa for m,_ in order):
        foot=f'各格为求解数。求解率和 CPU 覆盖全部档位，含失败。能耗只比较 {len(aa)} 种方法共同成功的 {co} 条，40 ℃ 没有共同成功样本。'
    scale=1 if k<3 else 1.28
    heatmap(f'0{k}_{g}',f'实验 {k}　{label}',unit+sub,foot,labels,aa,v,lambda a,j,x:int(x)/n,
        side,[('求解率',1.57*scale),('能耗（J）',1.50*scale),('CPU（ms）',1.74*scale)],6 if k<=2 else None)
def control(k):
    joint=k==4
    r=load('joint'if joint else 'heat')
    if not joint:r=[z for z in r if z['rate']=='all']
    field='scenes'if joint else 'ambient'
    columns=sorted(set(z[field]for z in r if z[field]!='all'),key=int)
    data={(z['A'],z[field]):z for z in r}
    data1={z['A']:z for z in r if z[field]=='all'}
    rows=methods;vals={};right={}
    for a in rows:
        x=data1[a]
        right[a]=[str(x['solved_a'])+' / '+str(x['solved_b']), f"{val(x,'energy_delta_pct'):+.3f}",f"{val(x,'cpu_a_ms'):.0f} / {val(x,'cpu_b_ms'):.0f}"]
        vals[a]=[str(data[a,l]['solved_a'])+' / '+str(data[a,l]['solved_b'])for l in columns]
    title='实验 4　联合调度与独立首选拼接'if joint else '实验 5　温度修正与参考功耗'
    sub='每格为联合 / 独立求解数，列为场景数，每档 50 条。独立选择时各场景互不传递资源与温度状态。'if joint else '每格为原方法 / 参考功耗的求解数，列为环境温度（℃），每档 150 条。两者都执行实际验温和能耗评价。'
    foot='绿色深浅按相对各自对照的净增求解数显示。能耗列按双方共同成功输入逐条计算后取平均，负值表示节能。CPU 按与求解数相同的顺序列出。'
    heatmap('04_joint'if joint else '05_correction',title,sub,foot,columns,rows,vals,
        lambda a,j,v:val(data[a,columns[j]],'net')/(45 if joint else 2),right,
        [('求解数',1.33),('能耗变化（%）',1.57),('CPU（ms）',1.76)])
def tests():
    keys=['New_tight21','New_tight23','New_load','New_long','New_warm','New_four']
    data={g:panel(g)for g in keys+['new']}
    if not data['new']:return
    v={a:[data[g][a]['solved_a']for g in keys]for a in methods}
    side={a:[data['new'][a]['solved_a'],f"{val(data['new'][a],'energy_delta_pct'):+.3f}",f"{val(data['new'][a],'cpu_a_ms'):.0f}"]for a in methods}
    heatmap('06_new','新抽取的 300 条任务','每列 50 条。前五列采用两类任务，末列为四类任务。八场景固定 128 请求/s，高温固定 144 请求/s。','单元格为求解数。能耗变化以各方法和 Exact+ 共同成功的输入为准，负值表示节能。各档配比编号配对，结果单列。',['21 ms','23 ms','160 请求/s','八场景','40 ℃','四类四场景'],methods,v,lambda a,j,x:int(x)/50,side,[('总计',1.05),('能耗变化（%）',1.62),('CPU（ms）',1.34)])
compare()
for k in [1,2,3,5]:mainfig(k)
for k in [4,5]:control(k)
tests()
def choices():
    d={r['arm']:r for r in load('shortlist')if r['panel']=='main'}
    rows=[a for a in ('ExactPlus','Four','Init','Final','Lean','Bare','Zhou','Li','CAuWS','Yao-GE')if a in d]
    f,axes=plt.subplots(1,3,figsize=(13.65,6.15))
    f.subplots_adjust(left=.137,right=.96,top=.712,bottom=.185,wspace=.26)
    n=int(d['ExactPlus']['common'])
    heading(f,'主实验　基线、精简版与四种文献算法',f'求解率与平均 CPU 时间覆盖全部 1,400 条。能耗统一使用选版表中 {len(d)} 种方法均求解成功的 {n:,} 条。','左图横轴从 80% 开始。右图为对数坐标，含失败输入的耗时。各文献算法为 X1 平台适配版，跨批计时仅作量级参考。')
    for j,(k,title) in enumerate([('pct','求解率（%）'),('J','平均系统能耗（J）'),('cpu_ms','平均 CPU 时间（ms）')]):
        ax=axes[j];grid(ax,len(rows),j==0)
        if j==0:
            ax.set_yticks(range(len(rows)),['Exact+'if a=='ExactPlus'else a for a in rows],fontsize=12)
            ax.set_xlim(80,101)
        elif j==1:ax.set_xlim(0,54)
        else:
            ax.set_xscale('log')
            ax.set_xticks([100,1000,10000],['100','1,000','10,000'])
            ax.minorticks_off()
            ax.set_xlim(70,125000)
        ax.set_title(title,fontsize=12.5,pad=13)
        ax.grid(axis='x',color=muted,linewidth=.65,zorder=-3)
        for i,a in enumerate(rows):
            x=val(d[a],k)
            c=gray if a in lit else navy if a=='ExactPlus' else teal if a in ('Lean','Bare')else blue
            if j==0 or j==2:
                ax.plot([80 if j==0 else 70,x],[i,i],color=c,lw=2.2)
                ax.scatter([x],[i],color=c,s=30,zorder=3)
            else:ax.barh(i,x,.39,color=c,zorder=3)
            text=f'{x:.2f}'if j<2 else f'{x:,.0f}'
            ax.annotate(text,(x,i),xytext=(7,0),textcoords='offset points',va='center',fontsize=11,color=c)
        ax.axhline(len(rows)-4.5,c=navy,lw=.9)
    save(f,'00_choices')
choices()

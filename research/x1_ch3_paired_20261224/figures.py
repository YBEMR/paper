"""Publication-sized plots. Use a separate Python environment from X1 for plotting."""
import os,sys,subprocess
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from data import read,T,names
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
import numpy as np
F=R/'figures';F.mkdir(exist_ok=True)
def install_font():
    family='Noto Sans CJK SC'
    try:fm.findfont(family,fallback_to_default=False)
    except ValueError:
        from fontTools.ttLib import TTFont
        spec=subprocess.check_output(['fc-match','-f','%{file}|%{index}',family],text=True)
        font,index=spec.split('|')
        single=Path(mpl.get_cachedir())/'NotoSC-Regular.otf'
        if not single.exists():TTFont(font,fontNumber=int(index)).save(single)
        fm.fontManager.addfont(str(single))
        fm.findfont(family,fallback_to_default=False)
    return family
mpl.rcParams.update({'font.family':install_font(),'font.size':9.4,'xtick.labelsize':8.8,'ytick.labelsize':8.8,
                     'axes.linewidth':.7,'axes.edgecolor':'#303337','axes.spines.top':False,'axes.spines.right':False,
                     'axes.titleweight':'normal','axes.titlesize':10.0,'legend.fontsize':8.7,'legend.frameon':False,
                     'axes.unicode_minus':False,'axes.labelpad':4,'svg.hashsalt':'X1v1','svg.fonttype':'path','pdf.fonttype':42,
                     'hatch.linewidth':.45,'xtick.major.size':3,'ytick.major.size':3})
ink='#263b4e';blue='#356586';orange='#a95b33';teal='#30695e'
colors=['#344f67','#c5d8e6','#e7c3a9','#b7cebf','#d4cddd']
hatches=['','//','...','\\\\','xx']
def base(ax):
    ax.set_axisbelow(True)
    ax.grid(axis='y',color='#d4d9dc',linewidth=.55,linestyle=(0,(3,3)))
def finish(f,stem):
    f.savefig(F/(stem+'.svg'),bbox_inches='tight',pad_inches=.06,metadata={'Date':None})
    f.savefig(F/(stem+'.png'),bbox_inches='tight',pad_inches=.06,dpi=240,facecolor='white')
    if '--pdf' in sys.argv:f.savefig(F/(stem+'.pdf'),bbox_inches='tight',pad_inches=.06)
    plt.close(f)
def grouped(section):
    vals=[80,120,160] if section=='E1' else [19,25,35]
    factor='每个场景的总释放速率（请求/s）' if section=='E1' else '相对截止时间（ms）'
    arms=['MP','Zhou','Li','CAserial','niknafs']
    cover={(q['point'],q['arm']):int(q['safe']) for q in read(T/'coverage.csv') if q['group']==section}
    energy={(q['point'],q['reference']):q for q in read(T/'serial.csv') if q['group']==section and q['scope']=='pair'}
    f,axs=plt.subplots(2,2,figsize=(7.05,4.95),sharey='row')
    f.subplots_adjust(wspace=.12,hspace=.34,left=.09,bottom=.14,right=.99,top=.84)
    for col,k in enumerate([2,4]):
        keys=[f'{k}k_{v}' for v in vals];xx=np.arange(3)
        u,d=axs[:,col]
        for ax in (u,d):
            base(ax);ax.set_xlim(-.52,2.52);ax.set_xticks(xx,list(map(str,vals)))
        u.set_title(['（a）两类任务','（b）四类任务'][col],pad=7)
        u.set_ylim(0,32);u.set_yticks([0,5,10,15,20,25,30])
        for i,a in enumerate(arms):
            kw=dict(color=colors[i],edgecolor='#303a42',hatch=hatches[i],linewidth=.52)
            u.bar(xx+(i-2)*.162,[cover[p,a] for p in keys],.155,**kw)
            if not i:continue
            vs=[energy[p,a]['mean_pct'] for p in keys]
            x=xx+(i-2.5)*.198
            d.bar(x,[float(z) if z else np.nan for z in vs],.186,**kw)
            for j,v in enumerate(vs):
                if not v:d.plot([x[j]],[0],'x',color='black',markersize=5,clip_on=False)
                ns=[int(energy[keys[j],b]['n']) for b in arms[1:]]
                if v and max(ns)==min(ns)<30 and i==1:
                    d.annotate('n='+str(ns[0]),(j,max(float(energy[keys[j],b]['mean_pct']) for b in arms[1:])),xytext=(0,3),textcoords='offset points',ha='center',fontsize=7.7)
                if v and min(ns)!=max(ns) and int(energy[keys[j],a]['n'])<30:
                    d.annotate('n='+energy[keys[j],a]['n'],(x[j],float(v)),xytext=(0,3),textcoords='offset points',ha='center',fontsize=6.9)
        d.axhline(0,color='0.2',linewidth=.7)
        d.set_xlabel(factor)
    axs[0,0].set_ylabel('可行任务流数（条）')
    axs[1,0].set_ylabel('平均配对节能率（%）')
    yy=axs[1,0].get_ylim();span=yy[1]-yy[0]
    axs[1,0].set_ylim(min(0,yy[0]),yy[1]+.10*span)
    f.legend([Patch(facecolor=colors[i],hatch=hatches[i],edgecolor='#303a42',lw=.52) for i in range(5)],
             ['MixedPrefix','Zhou','Li','CAuWS','Niknafs'],loc='upper center',ncol=5,bbox_to_anchor=(.53,.986),columnspacing=1.7,handlelength=1.8)
    finish(f,section)
def thermal():
    z=read(T/'thermal.csv');tr=read(T/'thermal_trace.csv')
    f,(l,r)=plt.subplots(1,2,figsize=(7.05,2.78))
    f.subplots_adjust(wspace=.31,left=.09,bottom=.19,right=.99,top=.85)
    for ax in (l,r):base(ax)
    for i,(tag,lab) in enumerate([('A0_35','空闲热平衡'),('A2600_35','历史负载')]):
        v=sorted([q for q in z if q['group']=='E3a' and bool(q['history_ms'])==bool(i)],key=lambda q:int(q['ambient_C']))
        trace=[q for q in tr if q['tag']==tag]
        color=[blue,orange][i];mk=['o','s'][i];style=['-','--'][i]
        l.plot([int(q['ambient_C']) for q in v],[float(q['J']) for q in v],color=color,ls=style,marker=mk,ms=4.5,lw=1.4,mfc='white',label=lab)
        r.plot([float(q['t_s']) for q in trace],[float(q['observed_max_C']) for q in trace],color=color,ls=style,marker=mk,markevery=40,ms=4,lw=1.25,mfc='white',label=lab)
    l.set_xticks([25,30,35,40]);l.set_ylabel('任务流总能耗（J）');l.set_xlabel('环境温度（℃）');l.set_ylim(120,144)
    r.set_xticks(np.arange(0,11,2));r.set_ylim(39,76);r.set_xlabel('执行时间（s）');r.set_ylabel('监测节点最高温度（℃）')
    l.set_title('（a）环境温度与能耗');r.set_title('（b）35 ℃ 下的温度轨迹')
    r.axvline(5,ls=':',color='.3',lw=.85)
    r.text(5.2,64.5,'场景边界',ha='left',va='center',fontsize=8.3)
    r.legend(loc='center left',bbox_to_anchor=(-.025,.5),handlelength=2.3,borderpad=.35)
    finish(f,'E3')
def ablate():
    z=read(T/'ablation.csv')
    f,(l,r)=plt.subplots(1,2,figsize=(7.05,3.4),gridspec_kw={'width_ratios':[1.0,1.0]})
    f.subplots_adjust(wspace=.12,left=.146,bottom=.18,right=.988,top=.74)
    contrasts=[('J0','S0'),('S1','S0'),('J1','J0'),('Jfirst','S1'),('J1','Jfirst'),('J1','Narrow'),('J1','S1')]
    for i,(a,b) in enumerate(contrasts):
        diffs=np.asarray([float(q[b])-float(q[a]) for q in z if q[a] and q[b]])
        counts=[int(sum(diffs>1e-7)),int(sum(abs(diffs)<=1e-7)),int(sum(diffs< -1e-7))]
        left=0
        for j,val in enumerate(counts):
            l.barh(i,val,left=left,height=.63,color=[blue,'#dce3e7','#d39c7a'][j],edgecolor=ink,lw=.5,hatch=['','','//'][j])
            if val>4:l.text(left+val/2,i,str(val),ha='center',va='center',color=['white',ink,'black'][j],fontsize=8.1,bbox=dict(fc='#d39c7a',ec='none',pad=.15) if j==2 else None)
            left+=val
        v=[100*(1-float(q[a])/float(q[b])) for q in z if q[a] and q[b]]
        r.plot(np.quantile(v,[.25,.75]),[i,i],lw=3.4,color='#96b8c9',solid_capstyle='butt')
        r.plot(np.median(v),i,'o',ms=4,mfc='white',mec=ink)
        r.plot(np.mean(v),i,'D',ms=3.6,mfc=orange,mec=orange)
    r.axvline(0,color='#4e5559',lw=.75,ls='--',zorder=0)
    for ax in [l,r]:ax.set_ylim(len(contrasts)-.4,-.6)
    l.set_yticks(range(len(contrasts)),[a+' / '+b for a,b in contrasts])
    r.set_yticks(range(len(contrasts)),['']*len(contrasts))
    l.set_xlim(0,73);l.set_xticks([0,15,30,45,60,73])
    l.set_title('（a）逐条比较能耗');l.set_xlabel('任务流数量（条）')
    from matplotlib.lines import Line2D
    handles=[Patch(fc=c,ec=ink,hatch=h,lw=.5) for c,h in [(blue,''),('#dce3e7',''),('#d39c7a','//')]]
    handles+=[Line2D([],[],lw=3.5,c='#96b8c9'),Line2D([],[],marker='o',mec=ink,mfc='white',ms=4.3,ls='none'),Line2D([],[],marker='D',color=orange,ms=3.8,ls='none')]
    f.legend(handles,['胜','平','负','四分位区间','中位数','均值'],ncol=6,loc='upper center',bbox_to_anchor=(.55,.992),columnspacing=1.25,handlelength=1.7)
    r.set_title('（b）配对节能率分布');r.set_xlabel('节能率（%）')
    r.set_axisbelow(True);r.grid(axis='y',color='#eeeeee',lw=.6)
    finish(f,'E4')
def scale():
    z=read(T/'scale_summary.csv');points=read(T/'scale.csv')
    f,(l,r)=plt.subplots(1,2,figsize=(7.05,2.74))
    f.subplots_adjust(wspace=.35,left=.085,bottom=.2,right=.98,top=.85)
    xx=[int(v['scenes']) for v in z]
    for ax in (l,r):
        base(ax);ax.set_xticks(xx);ax.set_xlabel('场景数量（个）')
        ax.set_xlim(1.6,8.4)
    for a,key,color in [(l,'mJ_request',blue),(r,'wall_s',teal)]:
        for k in xx:
            y=[float(q[key]) for q in points if int(q['scenes'])==k and q[key]]
            a.scatter(k+np.linspace(-.19,.19,len(y)),y,s=7,color=color,alpha=.28,linewidths=0)
        metric='mean_mJ_request' if a is l else 'median_s'
        a.plot(xx,[float(q[metric]) for q in z],color=color,marker='o',ms=4.2,mfc='white',lw=1.3)
    for k,q in zip(xx,z):
        r.plot([k,k],[float(q['q1_s']),float(q['q3_s'])],color=teal,lw=1.2,zorder=1)
    l.set_ylabel('每请求能耗（mJ）');l.set_title('（a）能耗及其均值')
    r.set_ylabel('求解时间（s）');r.set_title('（b）求解时间及其中位数')
    r.set_ylim(bottom=0)
    finish(f,'E5')
if __name__=='__main__':
    for item in ['E1','E2']:grouped(item)
    thermal();ablate();scale()

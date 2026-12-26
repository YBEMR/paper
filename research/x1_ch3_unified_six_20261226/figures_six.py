"""Six publication figures. No smoothing, no hard-coded result coordinates."""
import sys,os,json,csv,math,tempfile
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from tabulate_six import read,mean,lit,ab,T
os.environ.setdefault('MPLCONFIGDIR',str(Path(os.environ['S_WORK'])/'mpl'))
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator,FuncFormatter
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image
from datetime import datetime,timezone
for weight in ['Regular','Bold']:
 fn=Path(os.environ['S_WORK'])/('NotoSerifSC-'+weight+'.otf')
 if not fn.exists():
  TTFont('/usr/share/fonts/opentype/noto/NotoSerifCJK-'+weight+'.ttc',fontNumber=2).save(fn)
 fm.fontManager.addfont(str(fn))
out=Path(os.environ.get('S_FIGURES',P/'figures'));out.mkdir(exist_ok=True,parents=True)
teal,blue,ochre,red,purple='#007A70','#4F6E9A','#BE741C','#A34447','#755A8E'
navy='#1D3448';ink='#263D50';grey='#567082';grid='#D8E1E8';pal=[teal,blue,ochre,red,purple];marks=['o','s','^','D','v']
linestyles=['-','--','-.',':',(0,(4,2,1,2))]
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.75,
 'axes.spines.top':False,'axes.spines.right':False,'xtick.direction':'out','ytick.direction':'out',
 'text.color':navy,'axes.labelcolor':ink,'axes.edgecolor':grey,'xtick.color':ink,'ytick.color':ink,
 'xtick.labelsize':10.5,'ytick.labelsize':10,'legend.frameon':False,'lines.linewidth':1.7,
 'axes.axisbelow':True,'axes.unicode_minus':False,'svg.fonttype':'none','svg.hashsalt':'unified-six-26',
 'savefig.facecolor':'white','figure.facecolor':'white','hatch.linewidth':.5,'legend.fontsize':10.5})
def num(v):return float(v)if v!=''else np.nan
def load(n):return {(r['group'],r['arm']):r for r in read(n)}
def take(source,groups,field,m='Unified'):
 return np.array([num(source[g,m][field])for g in groups])
def fig(no,title,note):
 f,axes=plt.subplots(2,2,figsize=(11.8,7.7))
 f.subplots_adjust(left=.082,right=.974,top=.813,bottom=.13,wspace=.27,hspace=.59)
 f.text(.046,.943,f'{no:02d}',fontsize=17,color=teal,weight='bold')
 f.text(.093,.943,title,fontsize=17,weight='bold')
 f.add_artist(Line2D([.046,.974],[.922,.922],transform=f.transFigure,color=navy,lw=1))
 f.text(.046,.026,note,fontsize=10,color=grey)
 for ax in axes.flat:
  ax.grid(axis='y',color=grid,linewidth=.65)
  ax.tick_params(length=3,pad=4)
 return f,axes.flatten()
def finish(f,n):
 f.canvas.draw()
 ren=f.canvas.get_renderer()
 for o in f.findobj(mpl.text.Text):
  if not o.get_visible()or not o.get_text()or o.axes is None:continue
  r=o.get_window_extent(ren)
  if o in o.axes.texts:assert f.bbox.contains(r.x0,r.y0)and f.bbox.contains(r.x1,r.y1),o.get_text()
 svg=out/(n+'.svg')
 f.savefig(svg,metadata={'Date':None})
 svg.write_text('\n'.join(line.rstrip()for line in svg.read_text().splitlines())+'\n')
 f.savefig(out/(n+'.png'),dpi=187)
 plt.close(f)
 # Re-encode on a palette only for the repository preview. The SVG keeps all data.
 p=out/(n+'.png')
 with Image.open(p)as im:im.convert('RGB').quantize(255,method=0,dither=Image.Dither.NONE).save(p,optimize=True)
def title(ax,letter,t,unit):
 ax.set_title('('+letter+')  '+t,loc='left',fontsize=12.3,pad=8,weight='bold')
 ax.set_ylabel(unit,labelpad=5)
def line(ax,x,y,i,label=None):
 ax.plot(x,y,marker=marks[i],color=pal[i],ls=linestyles[i],ms=5 if i else 5.8,mec=pal[i],
         mfc='white' if i else pal[i],lw=1.55 if i else 2,zorder=7-i,label=label)
def methods(f):
 hs=[Line2D([],[],marker=marks[i],ms=5,color=pal[i],ls=linestyles[i],mfc='white'if i else pal[i],lw=1.9) for i in range(5)]
 f.legend(hs,['本文算法 Unified',*lit[1:]],ncol=5,loc='upper center',bbox_to_anchor=(.51,.922),columnspacing=2.25)
def ticks(ax,x,labels):ax.set_xticks(x,labels)
def grouped(ax,x,ys,top=100):
 w=.81/len(ys)
 for i,y in enumerate(ys):
  ax.bar(x+w*(i-(len(ys)-1)/2),y,w*.94,color=pal[i],edgecolor='white',linewidth=.3,hatch=['','//','..','\\\\','xx'][i])
 ax.set_ylim(0,top*1.06);ax.set_yticks(np.linspace(0,top,6))
def basic(ax,x,y,c=teal,precision=0,top=None):
 ax.bar(x,y,.54,color=c)
 for u,v in zip(x,y):ax.annotate(f'{v:.{precision}f}',(u,v),xytext=(0,4),textcoords='offset points',ha='center',va='bottom',color=navy,fontsize=10.2)
 ax.set_ylim(0,top or (max(y)*1.27 or 1))
def condition(e):
 levels,axname,fn,desc,xname=([80,96,112,128,144,160],'rate','exp1_load','任务负载与调度性能','请求速率（请求/s）')if e==1 else ([19,21,23,25,30,35],'deadline','exp2_deadline','实时性约束与调度性能','相对截止时间（ms）')
 data=load(fn);x=np.arange(len(levels))
 f,a=fig(e,desc,'每档 50 条随机任务流。能耗仅比较本档五方共同成功的样本，括号内为样本数。无共同解处留空。横轴按实验档位等距排列。')
 methods(f)
 for i,k in enumerate((2,4)):
  label='两类任务' if k==2 else '四类任务'
  groups=[f'E{e}_{axname}_K{k}_{v}'for v in levels]
  title(a[i],'ab'[i],label+'的求解率','求解率（%）')
  grouped(a[i],x,[take(data,groups,'pct',m)for m in lit])
  ticks(a[i],x,levels);a[i].set_xlabel(xname)
  title(a[i+2],'cd'[i],label+'的共同解能耗','系统总能耗（J）')
  for idx,m in enumerate(lit):line(a[i+2],x,take(data,groups,'common_J',m),idx)
  ticks(a[i+2],x,[f'{l} ({int(q)})'for l,q in zip(levels,take(data,groups,'common_n'))])
  a[i+2].set_xlabel(xname);a[i+2].set_xlim(-.37,len(x)-.63)
 finish(f,fn)
def scale():
 groups=[f'E3_scenes_K2_{s}'for s in range(2,9)]
 ds=load('exp3_scale');x=np.arange(2,9)
 f,a=fig(3,'场景数量、能耗与求解开销','每档 50 条，两类任务，128 请求/s，35 ms。CPU 时间包含失败并排除预热。能耗下方括号为每档五方共同解数。')
 methods(f)
 title(a[0],'a','不同场景数量下的求解率','求解率（%）')
 grouped(a[0],x,[take(ds,groups,'pct',m)for m in lit])
 ticks(a[0],x,x);a[0].set_xlabel('场景数')
 for ax,letter,field,name,unit in [(a[1],'b','common_J','各档共同解能耗','系统总能耗（J）'),(a[2],'c','cpu_s','全组平均求解时间','CPU 时间（s，对数轴）'),(a[3],'d','matched_J','各档均成功的固定编号','系统总能耗（J）')]:
  if field=='matched_J':name+='  (n = '+ds[groups[0],'Unified']['matched_n']+')'
  title(ax,letter,name,unit)
  for idx,m in enumerate(lit):line(ax,x,take(ds,groups,field,m),idx)
  if field=='cpu_s':ax.set_yscale('log')
  ticks(ax,x,[f'{s} ({int(q)})'for s,q in zip(x,take(ds,groups,'common_n'))]if field=='common_J' else x)
  ax.set_xlabel('场景数');ax.set_xlim(1.65,8.35)
 finish(f,'exp3_scale')
def heatfig():
 data=load('exp5_heat')
 f,a=fig(5,'热环境、初始热状态与连续温限','两类任务，160 请求/s，35 ms。各子图单独改变一项条件。轨迹为预先固定的 01 号输入，10 ms 采样仅作展示，验收另做连续温度检验。')
 f.text(.046,.877,'每档 50 条。热感知版与参考温度版均用同一物理模型验收。能耗曲线只取各档、两版均成功的相同编号。',fontsize=11,color=ink)
 ax=a[0];levels=[25,30,35,40];groups=[f'E5_ambient_K2_{s}'for s in levels]
 title(ax,'a','环境温度与平均能耗  (n = '+data[groups[0],'Unified']['matched_n']+')','系统总能耗（J）')
 line(ax,levels,take(data,groups,'matched_J'),0,'Unified')
 line(ax,levels,take(data,groups,'matched_J','Reference'),1,'参考温度版')
 ax.legend(loc='upper left');ticks(ax,levels,levels);ax.set_xlabel('环境温度（℃）')
 ax=a[1];levels=[0,350,280,260,235];groups=[f'E5_period_K2_{s}'for s in levels]
 x=np.arange(5)
 title(ax,'b','历史负载与平均能耗  (n = '+data[groups[0],'Unified']['matched_n']+')','系统总能耗（J）')
 y=take(data,groups,'matched_J');line(ax,x,y,0)
 for i,v in enumerate(y):ax.annotate(f'{v:.2f}',(i,v),xytext=(0,7),textcoords='offset points',ha='center',fontsize=10)
 ax.set_ylim(y.min()-.45,y.max()+.67);ax.set_xlim(-.32,4.38)
 ticks(ax,x,['空闲','350','280','260','235']);ax.set_xlabel('历史负载周期（ms）')
 ax=a[2];groups=['E5_limit_K2_76','E5_limit_K2_78','E5_limit_K2_80','E5_ambient_K2_40']
 x=np.arange(len(groups));u=take(data,groups,'solved');v=take(data,groups,'thermo_fail')
 title(ax,'c','进入验温环节的输入及结果','任务流数量（条）')
 ax.bar(x,u,.57,color=teal,label='通过验温');ax.bar(x,v,.57,bottom=u,color=ochre,label='无安全候选',hatch='//',edgecolor='white',linewidth=.2)
 for i,(z,h)in enumerate(zip(u,v)):
  ax.text(i,z/2,str(int(z)),color='white',ha='center',va='center',weight='bold')
  if h:ax.text(i,z+h/2,str(int(h)),color=navy,ha='center',va='center',weight='bold',bbox=dict(facecolor='white',edgecolor='none',pad=.5))
 ticks(ax,x,['35 / 76','35 / 78','35 / 80','40 / 80']);ax.set_ylim(0,39);ax.legend(ncol=2,loc='upper center',fontsize=10)
 ax.set_xlabel('环境温度 / 温限（℃）')
 ax=a[3];trace=read('thermal_trace')
 title(ax,'d','不同环境温度下的最热节点轨迹','温度（℃）')
 for i,val in enumerate([25,30,35,40]):
  t=f'T_ambient_{val}_01'if val!=35 else 'C2_160_35_01'
  d=[r for r in trace if r['tag']==t and r['arm']=='Unified'];assert len(d)==205
  ax.plot([num(r['ms'])/1000 for r in d],[num(r['hot_C'])for r in d],label=f'{val} ℃',color=pal[i],ls=linestyles[i],lw=1.6)
 ax.axvline(1.,ls=':',color=grey,lw=1);ax.axhline(80,ls='--',color='#2C3441',lw=1)
 ax.set_ylim(51,82);ax.set_xlim(0,2.04);ax.set_xlabel('任务执行时间（s）');ax.legend(ncol=4,loc='lower center',fontsize=9.3,columnspacing=1.15)
 finish(f,'exp5_heat')
if __name__=='__main__'and '--heat'in sys.argv:heatfig()
def seqfig():
 data=load('exp4_seq')
 f,a=fig(4,'跨场景联合调度与场景顺序','每档 50 组。两种策略均保留资源占用及温度。右下图每个点是一对正反顺序均成功的输入，变化率为（逆序能耗 / 原序能耗 − 1）× 100%。')
 f.text(.046,.877,'前三幅图按 128 请求/s 逐步增加场景。最后一幅图保持任务量不变，仅交换两个场景的顺序。',fontsize=11,color=ink)
 x=np.arange(2,9);groups=[f'E3_scenes_K2_{s}'for s in x]
 title(a[0],'a','每档成功求解数','成功输入数（条）')
 for i,m in enumerate(['Unified','Sequential']):line(a[0],x,take(data,groups,'solved',m),i,['联合调度','逐场景调度'][i])
 a[0].set_ylim(47.6,50.45);a[0].set_yticks([48,49,50]);a[0].legend(loc='lower left')
 title(a[1],'b','联合调度相对逐场景的节能率','平均节能率（%）')
 line(a[1],x,take(data,groups,'pair_saved_pct','Sequential'),0,'联合调度（至多 4 条）')
 line(a[1],x,take(data,groups,'U_first_saves_pct'),1,'仅取联合调度首条')
 a[1].axhline(0,lw=.8,color=grey)
 a[1].legend(loc='best',fontsize=10)
 title(a[2],'c','全样本平均开销','CPU 时间（ms）')
 for i,m in enumerate(['Unified','Sequential']):line(a[2],x,1000*take(data,groups,'cpu_s',m),i,['联合调度','逐场景调度'][i])
 a[2].legend(loc='upper left')
 for ax in a[:3]:ticks(ax,x,x);ax.set_xlabel('场景数')
 ax=a[3];title(ax,'d','交换顺序后的逐条能耗变化','能耗变化率（%）')
 changes=read('exp4_pairs');labs=[]
 for i,(r,m)in enumerate([(128,'Unified'),(128,'Sequential'),(160,'Unified'),(160,'Sequential')]):
  both=[s for s in changes if s['arm']==m and int(s['rate'])==r and s['abs_gap_pct']!='']
  v=[100*(float(s['J_BA'])/float(s['J_AB'])-1)for s in both]
  labs.append(('联合'if i%2==0 else '逐段')+f' ({len(v)})')
  # Deterministic horizontal jitter only. Paired vertical values are exact.
  dx=[.34*(((int(s['pair'])*17)%51)/50-.5)for s in both]
  ax.scatter(i+np.array(dx),v,s=11,alpha=.61,c=pal[i%2],lw=0)
  ax.plot([i-.27,i+.27],[np.median(v)]*2,color=navy,lw=1.6)
 ticks(ax,np.arange(4),labs);ax.axhline(0,ls=':',color=grey,lw=.9);ax.axvline(1.5,ls='--',color=grid,lw=1)
 ax.set_xlabel('128 请求/s                     160 请求/s')
 finish(f,'exp4_order')
def ablationfig():
 data=load('exp6_mechanisms');ds=[data['primary1400',m]for m in ab]
 f,a=fig(6,'三项机制对求解率、能耗和开销的影响','前三幅图按不同输入去重。右下图单列既有两场景 19 ms 压力网格，含 727 种已知可行组合。该网格参与过候选规则设计。')
 f.text(.046,.877,'每次只去掉一项。去补充指取消空集合的前缀候选构造，去回放指取消首选映射满频重试，去调频指直接验收初始排程。',fontsize=11,color=ink)
 labels=['完整算法','去补充','去回放','去调频'];x=np.arange(4)
 for i,(name,field,unit,digits,fac)in enumerate([('不同输入的求解数  (n = 1400)','solved','成功输入数（条）',0,1),('四版共同成功的平均能耗  (n = '+ds[0]['common_n']+')','common_J','系统总能耗（J）',2,1),('全样本平均开销','cpu_s','CPU 时间（ms）',1,1000)]):
  ax=a[i];title(ax,'abc'[i],name,unit)
  y=np.array([float(r[field])*fac for r in ds])
  basic(ax,x,y,c=[teal,blue,blue,blue],precision=digits,top=y.max()*1.2)
  ticks(ax,x,labels)
 ax=a[3];title(ax,'d','候选补充对压力网格的影响','成功组合数（种）')
 d={r['arm']:r for r in read('exp6_grid')};y=np.array([int(d[k]['solved'])for k in ['NoPrefix','Unified']])
 ax.bar([0,1],y,.54,color=[blue,teal]);ax.set_ylim(0,820)
 for k,n in enumerate(y):ax.text(k,n-52,str(n),ha='center',va='center',color='white',weight='bold')
 ax.axhline(int(d['Unified']['feasible']),color=grey,ls='--',lw=.95)
 ax.text(-.29,750,'已知可行 727 种',fontsize=10,color=grey)
 ticks(ax,[0,1],['去掉候选补充','完整算法'])
 finish(f,'exp6_ablation')
if __name__=='__main__'and '--heat'not in sys.argv:
 if '--partial'not in sys.argv:condition(1);condition(2);scale()
 seqfig();heatfig();ablationfig()

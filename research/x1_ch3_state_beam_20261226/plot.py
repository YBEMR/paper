import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import S,read,ROOT as P,tab as T,widths
OUT=Path(os.environ.get('BEAM_FIGURES',P/'figures'));OUT.mkdir(exist_ok=True,parents=True)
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
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.7,'axes.spines.top':False,'axes.spines.right':False,'text.color':'#1D3448','axes.labelcolor':'#283F51','axes.edgecolor':'#5B7184','xtick.color':'#283F51','ytick.color':'#283F51','axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none','svg.hashsalt':'X1-cb722ab','figure.facecolor':'white','hatch.linewidth':.65})

def save(fig,name):
    svg=OUT/(name+'.svg')
    fig.savefig(svg,metadata={'Date':None})
    svg.write_text('\n'.join(t.rstrip()for t in svg.read_text().splitlines())+'\n')
    png=OUT/(name+'.png');fig.savefig(png,dpi=210);plt.close(fig)
    with Image.open(png)as img:img.convert('RGB').quantize(255,method=0,dither=Image.Dither.NONE).save(png,optimize=True)

def compare():
    main={(r['scope'],r['method']):r for r in read(T/'overview.csv')}
    methods=['Independent','Sequential','Unified']+['State'+str(w)for w in widths]
    names=['独立选择','逐场景','Unified']+['状态传递  '+str(w)+' 条'for w in widths]
    r=[main['unique',a]for a in methods]
    colors=['#8A9CA9','#3F648B','#C37A21']+['#087867']*5
    n,co=r[0]['n'],r[0]['common']
    fig,axes=plt.subplots(1,3,figsize=(13.5,5.05),gridspec_kw={'width_ratios':[1,.92,1]})
    fig.subplots_adjust(left=.126,right=.983,bottom=.173,top=.807,wspace=.22)
    y=np.array([0,1,2,3.35,4.35,5.35,6.35,7.35])
    def col(a,title):
        a.set_title(title,loc='left',pad=14,weight='bold',fontsize=13.6)
        a.set_ylim(y[-1]+.65,-.65)
        a.set_yticks(y,labels=names if a is axes[0] else ['']*len(y))
        a.tick_params(axis='y',length=0,pad=10)
        a.tick_params(axis='x',length=3)
        a.axhline(2.67,color='#AEBECD',ls='--',lw=.85)
        a.grid(axis='x',color='#DDE5EC',lw=.6)
        a.spines['left'].set_visible(False)
    a,b,c=axes
    col(a,'(a)  求解率（%）');col(b,'(b)  相对逐场景节能率（%）');col(c,'(c)  平均 CPU 时间（ms）')
    v=[float(x['rate_pct'])for x in r]
    a.barh(y,v,color=colors,height=.51);a.set_xlim(0,110);a.set_xticks([0,25,50,75,100])
    for i,x in enumerate(v):
        a.text(x+1.9,y[i],f'{x:.1f}',va='center',fontsize=11.2)
    v=[float(x['common_vs_seq_pct'])for x in r]
    lo=min(min(v),0);hi=max(max(v),.02);gap=(hi-lo)*.04
    b.set_xlim(lo-5*gap,hi+7*gap)
    b.axvline(0,color='#889DAF',lw=.8)
    for i,x in enumerate(v):
        b.plot([0,x],[y[i]]*2,lw=1.9,color=colors[i])
        b.scatter(x,y[i],s=43,color=colors[i],zorder=3)
        b.text(x+gap*1.55,y[i],f'{x:.3f}',va='center',fontsize=11.2)
    v=[float(x['cpu_ms'])for x in r]
    c.barh(y,v,color=colors,height=.51);c.set_xlim(0,max(v)*1.22)
    for i,x in enumerate(v):c.text(x+max(v)*.023,y[i],f'{x:.1f}',va='center',fontsize=11.2)
    fig.text(.022,.937,'X1 双任务离线调度',weight='bold',fontsize=15)
    fig.text(.25,.937,'跨场景资源检查与热状态传递',fontsize=13,color='#425E75')
    fig.text(.022,.047,f'求解率和时间按 {n} 个去重输入统计。节能率按 13 个版本均成功的 {co} 个输入逐条计算后取平均。路径数指中间保留宽度，最终至多调频 4 条。',fontsize=10.6,color='#476074')
    save(fig,'comparison')

def lines():
    o={(x['scope'],x['method']):x for x in read(T/'overview.csv')}
    p={(x['scope'],x['method'],x['relative_to']):x for x in read(T/'paired.csv')}
    fig,axes=plt.subplots(1,2,figsize=(12.1,4.35))
    fig.subplots_adjust(left=.082,right=.97,bottom=.22,top=.78,wspace=.265)
    a,b=axes;col='#087867';grey='#42698B';x=np.arange(5)
    for ax in axes:
        ax.spines['right'].set_visible(False);ax.set_xticks(x,labels=widths)
        ax.set_xlabel('中间保留路径数（条）');ax.set_xlim(-.32,4.32)
        ax.grid(axis='y',lw=.6,color='#DDE5EC')
    a.set_title('(a)  保留 16 条时的末段调频开销',weight='bold',fontsize=13.5,loc='left',pad=22)
    b.set_title('(b)  传递温度后改变的最终方案',weight='bold',fontsize=13.5,loc='left',pad=22)
    d=[r for r in read(T/'end_summary.csv')if r['scope']=='unique'and r['method'].startswith('End')]
    assert [r['method']for r in d]==['End1','End2','End4']
    v=[float(z['cpu_ms'])for z in d]
    a.set_xticks([0,1,2],['1','2','4']);a.set_xlim(-.62,2.62)
    a.set_xlabel('末段调频路径数上限（条）')
    a.bar(np.arange(3),v,.52,color=grey);a.set_ylim(0,max(v)*1.28)
    for i,z in enumerate(v):
        a.text(i,z+max(v)*.04,f'{z:.1f} ms',ha='center',fontsize=11)
        a.text(i,z/2,d[i]['solved']+' 条解',ha='center',color='white',weight='bold')
    a.set_ylabel('平均 CPU 时间（ms）')
    d=[p['unique','State'+str(w),'Fixed'+str(w)]for w in widths]
    v=[int(z['both'])-int(z['same_winner'])for z in d]
    b.bar(x,v,.53,color=col);b.set_ylim(0,max(v)*1.24+1)
    for i,z in enumerate(v):b.text(i,z+max(v)*.036,str(z),ha='center',fontsize=11.5)
    b.set_ylabel('共同解中方案改变数（条）')
    fig.text(.026,.047,'左图取末段预算补测的全部 946 条输入。右图对比相同宽度下传递温度与固定初温的版本，只计最终方案不同的共同解。',fontsize=10,color='#476074')
    save(fig,'mechanisms')
compare()
lines()

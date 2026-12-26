"""Two orthogonal diagnostics. The right panel holds the same 19 IDs throughout."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs_probe import S,read,P
T=Path(os.environ.get('P_TABLES',P/'tables'));OUT=Path(os.environ.get('P_FIGURES',P/'figures'));OUT.mkdir(exist_ok=True,parents=True)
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
mpl.rcParams.update({'font.family':['Liberation Serif','Noto Serif CJK SC'],'font.size':11,'axes.linewidth':.7,'axes.spines.top':False,'axes.spines.right':False,'text.color':'#1D3448','axes.labelcolor':'#283F51','axes.edgecolor':'#5B7184','xtick.color':'#283F51','ytick.color':'#283F51','axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none','svg.hashsalt':'X1-2631c96','figure.facecolor':'white','hatch.linewidth':.65})
def panel():
 fig,axes=plt.subplots(1,2,figsize=(12.5,4.6))
 fig.subplots_adjust(left=.066,right=.976,bottom=.205,top=.762,wspace=.25)
 c=['#38618C','#007964','#C87A18']
 for a in axes:a.grid(axis='y',color='#DAE3E9',lw=.65);a.tick_params(length=3)
 a,b=axes
 def label(a,t):a.set_title(t,weight='bold',fontsize=13.8,pad=44,loc='left')
 label(a,'(a)  时序检查的位置与八场景求解数')
 label(b,'(b)  负载变化与温度修正的节能收益')
 data={(r['group'],r['arm']):r for r in read(T/'boundary.csv')}
 G=['n8','dense','tight','swing','block']
 for j,(k,name) in enumerate([('Unified','原联合搜索'),('Prefix4','提前检查前缀'),('Sequential','逐场景')]):
  x=np.arange(5)+(j-1)*.27;y=[int(data[g,k]['solved']) for g in G]
  a.bar(x,y,.254,color=c[j],hatch=['','///','...'][j],edgecolor='white',linewidth=.4,label=name)
  for p,v in zip(x,y):a.text(p,v+1.0,str(v),fontsize=10,ha='center')
 a.set_xticks(np.arange(5),['常规','加负载','紧期限','高低交替','先高后低'])
 a.set_ylim(0,57);a.set_yticks(np.arange(0,51,10));a.set_ylabel('求解数量（条）');a.margins(x=.03)
 a.legend(loc='lower center',ncol=3,bbox_to_anchor=(.47,1.012),fontsize=10.6,columnspacing=1.1,handlelength=1.5)
 data={(int(r['rate']),int(r['ambient'])):r for r in read(T/'fixed.csv')if r['scenes']=='2'and r['arm']=='Unified'}
 rates=[128,144,160]
 for j,temp in enumerate((35,40)):
  vals=[float(data[r,temp]['saved_pct'])for r in rates];assert all(data[r,temp]['n']=='19' for r in rates)
  b.plot(rates,vals,marker=['s','o'][j],ms=6,lw=2,color=c[j],ls=['--','-'][j],label=f'环境温度 {temp} ℃')
  for x,y in zip(rates,vals):b.annotate(f'{y:.3f}%',(x,y),xytext=(0,10 if j else -15),textcoords='offset points',ha='center',fontsize=10.6,color=c[j])
 b.set_ylim(0,.70);b.set_xlim(123,165);b.set_xticks(rates);b.set_ylabel('平均节能率（%）');b.set_xlabel('请求速率（请求/s）',labelpad=4)
 b.legend(loc='lower center',ncol=2,bbox_to_anchor=(.48,1.012),fontsize=10.6)
 fig.text(.024,.043,'左图每档 50 条。常规为 128 请求/s、35 ms，加负载为 144 请求/s，紧期限为 23 ms。右图固定两场景的同一批 19 个编号，以关闭两处温度修正为对照。',fontsize=10,color='#465E70')
 svg=OUT/'diagnosis.svg'
 fig.savefig(svg,metadata={'Date':None});svg.write_text('\n'.join(t.rstrip()for t in svg.read_text().splitlines())+'\n')
 png=OUT/'diagnosis.png';fig.savefig(png,dpi=200);plt.close(fig)
 with Image.open(png)as im:im.convert('RGB').quantize(255,method=0,dither=Image.Dither.NONE).save(png,optimize=True)
panel()

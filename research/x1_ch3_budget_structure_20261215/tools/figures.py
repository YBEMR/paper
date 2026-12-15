"""Small, fully deterministic SVG figures. Read the same CSVs as the report."""
from pathlib import Path
import sys,html
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *
navy='#17324A';muted='#466076';teal='#087865';red='#B54A32';blue='#265FA2';grid='#D6E1E7';bg='#F3F7FA'
def rect(x,y,w,h,fill,r=0):
    art.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>')
def text(x,y,s,size=16,c=navy,bold=0,anchor='start'):
    art.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{c}" text-anchor="{anchor}">{html.escape(str(s))}</text>')
def line(x,y,X,Y,c=grid,w=1,dash=''):
    art.append(f'<line x1="{x}" x2="{X}" y1="{y}" y2="{Y}" stroke="{c}" stroke-width="{w}" stroke-dasharray="{dash or "none"}"/>')
def dot(x,y,r,c):
    art.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>')
def begin(h,title,sub):
    global art
    art=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1140" height="{h}" viewBox="0 0 1140 {h}" font-family="Segoe UI, Microsoft YaHei, Noto Sans CJK SC, sans-serif"><title>{html.escape(title)}</title>']
    rect(0,0,1140,h,'white')
    rect(32,30,7,32,teal)
    text(56,55,title,26,navy,1)
    text(56,86,sub,16,muted)
def savefig(name):
    p=ROOT/'figures';p.mkdir(exist_ok=True)
    (p/(name+'.svg')).write_bytes(('\n'.join(art+['</svg>'])+'\n').encode())
def coverage():
    d={r['variant']:r for r in readcsv(ROOT/'unified_search.csv') if r['tag']=='four_mix_8'}
    begin(545,'检查次数与设备映射覆盖 · four_mix_8','颜色表示不同口径。每一行都使用 20 个构造种子和最多 4 个调频映射。条长在各列内比较。')
    text(54,137,'搜索方案',16,navy,1)
    for x,col,v in [(239,'检查次数',blue),(505,'合法映射',teal),(762,'实际调频',muted),(980,'能耗变化',red)]:text(x,137,col,16,v,1)
    for i,k in enumerate(('C0','C1','C2','C2wide','C3','C4')):
        r=d[k];y=178+52*i
        if not i%2:rect(34,y-29,1072,49,bg,5)
        text(54,y,k if k!='C2wide' else 'C2 放宽',17,navy,1)
        for x,f,scale,v in [(239,'checks',1536,blue),(505,'legal_maps',128,teal),(762,'dp',4,muted)]:
            value=int(r[f]);w=155 if x<700 else 116
            rect(x,y-13,w,12,grid,3);rect(x,y-13,max(2,w*value/scale),12,v,2)
            text(x+w+12,y,value,17,v,1)
        val=float(r['delta_pct']);text(980,y,'基准' if not val else f'{val:+.3f}%',17,red if val else navy,1)
    line(40,473,1100,473)
    text(53,504,'C2 的前 384 项时序都合法，却只有一种设备映射。扩大到 1536 项后，仍未找到 C0 的最低能耗排程。',16,muted)
    savefig('coverage')
def nomination():
    data=readcsv(ROOT/'nomination_ablation.csv')
    begin(482,'扩大提名名额能否补偿取消潜力估计？','仅按初始能耗排序。条长表示相对 Core 的整机能耗增幅。右侧列出同样 8 个名额下保留潜力修正的结果。')
    for x,s in [(52,'输入'),(270,'按初始能耗取 4 个'),(552,'按初始能耗取 8 个'),(862,'按潜力修正取 8 个')]:
        text(x,133,s,16,navy,1)
    for i,t in enumerate(['PMMI','four_mix_4','four_mix_8','added_idle','added_hot']):
        y=181+48*i
        if not i%2:rect(36,y-29,1068,46,bg,5)
        text(52,y,t,17,navy,1)
        for x,k in [(270,'J4'),(552,'J8'),(862,'P8')]:
            r=next(a for a in data if a['tag']==t and a['variant']==k);v=float(r['delta_pct'])
            c=red if v>.25 else teal
            if k!='P8':
                rect(x,y-14,145,13,grid,3)
                if v>0:rect(x,y-14,100*v,13,c,2)
                line(x+25,y-22,x+25,y+5,navy,2)
            text(x+(157 if k!='P8' else 49),y,f'{v:+.3f}%' if v else '持平',17,c,1)
    line(40,405,1100,405)
    text(52,444,'深色刻线为单工况增幅 0.25%。这里展示 J4 退化超过该线的全部工况，完整 17 项见提名明细表。',16,muted)
    savefig('nomination')
def energy_time():
    data=readcsv(ROOT/'timing_summary.csv')
    begin(1080,'求解时间与整机能耗 · 串行冷进程','横轴为秒，点表示中位数，线段表示最小至最大值。右侧为焦耳与相对 C0 的差异。绿色表示该输入实测的非支配点。')
    x0=233;width=465
    end=max(22,math.ceil(max(float(d['max_elapsed_s'])for d in data)+.5))
    def pos(v):return x0+float(v)/end*width
    for u in (0,5,10,15,18,20,end):
        text(pos(u),131,str(u),14,muted,0,'middle')
        line(pos(u),143,pos(u),998,'#9AB0BB' if u in [15,18,20] else grid,1,'5,4')
    for x,s in [(55,'方法'),(742,'秒'),(839,'能耗 / J'),(993,'变化')]:text(x,131,s,16,navy,1)
    y=150
    for t in ('PLLI','heavy_8','four_mix_8','PMMI'):
        rect(34,y,1070,30,'#E7EFF4',5);text(53,y+21,t,17,navy,1);y+=54
        for d in (r for r in data if r['tag']==t):
            v=float(d['delta_pct']);m=float(d['elapsed_s']);c=teal if d['pareto_observed']=='True' else muted
            text(53,y,d['variant']+'  ·  n='+d['n'],16,c,1 if c==teal else 0)
            line(pos(d['min_elapsed_s']),y-5,pos(d['max_elapsed_s']),y-5,c,3)
            dot(pos(m),y-5,6,c)
            text(742,y,f'{m:.2f}',16,c,1)
            text(839,y,'%.4f'%float(d['J']),16,navy)
            text(993,y,f'{v:+.4f}%' if v else '持平',16,red if v>.25 else c)
            y+=40
        y-=6
    text(49,1042,'每个输入独立比较。非支配仅依赖已测时间中位数与能耗，不代表差异显著或通过交付与精简判据。',16,muted)
    savefig('energy_time')
if __name__=='__main__':
    coverage();nomination()
    if (ROOT/'timing_summary.csv').exists():energy_time()

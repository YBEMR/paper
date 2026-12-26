"""Portable SVG output directly from measured data. Standard library only."""
import csv,sys
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape
root=Path(__file__).resolve().parent
def read(name):
    with (root/'tables'/(name+'.csv')).open() as f:return list(csv.DictReader(f))
names=['Three','Unified','Slim']
legend=['原三模块版','统一候选版','Bridge 精简版']
inks=['#526D97','#008376','#CD6526']
titles=['历史 450','开发 250','留出 250','网格 2401','去重 3251']
groups=['legacy450','dev250','hold250','grid2401','distinct3251']
dark='#173049'
muted='#455F77'
grid='#D9E2E9'
svg=[]
def txt(x,y,t,size=17,weight=400,fill=dark,pos='start'):
    svg.append(f'<text x="{x:g}" y="{y:g}" fill="{fill}" font-size="{size}" font-weight="{weight}" text-anchor="{pos}">{escape(str(t))}</text>')
def rect(x,y,w,h,ink):
    svg.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="2" fill="{ink}"/>')
def line(x,y,X,Y,color=grid,width=1):
    svg.append(f'<path d="M{x:g},{y:g} L{X:g},{Y:g}" fill="none" stroke="{color}" stroke-width="{width}"/>')
def start(title,desc,h):
    svg.clear()
    svg.extend([f'<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="{h}" viewBox="0 0 1160 {h}" role="img">',
        f'<title>{escape(title)}</title><desc>{escape(desc)}</desc>',
        '<g font-family="Noto Sans CJK SC, Microsoft YaHei, PingFang SC, sans-serif">'])
    rect(0,0,1160,h,'#FFFFFF')
    txt(45,53,title,30,700)
    txt(46,88,desc,17,400,muted)
    for i,(label,color) in enumerate(zip(legend,inks)):
        rect(46+i*192,113,20,15,color)
        txt(76+i*192,127,label,17,500)
def save(name):
    svg.append('</g></svg>')
    text='\n'.join(svg)+'\n'
    ElementTree.fromstring(text)
    (root/(name+'.svg')).write_text(text)
def bars(name,title,desc,footer,field,scale,units,top,ticks,places):
    by={z['batch']:z for z in read('summary') if z['series']=='all'}
    start(title,desc,682)
    L,R,base,height=90,1134,550,360
    for tick in ticks:
        y=base-height*tick/top
        line(L,y,R,y)
        txt(L-14,y+5,str(tick)+('%' if units=='%' else ''),16,400,muted,'end')
    for i,(label,key) in enumerate(zip(titles,groups)):
        x=L+(i+.5)*(R-L)/len(groups)
        z=by[key]
        for j,a in enumerate(names):
            b=x+60*(j-1)
            value=float(z[a+'_'+field])*scale
            assert 0<=value<=top
            y=base-height*value/top
            rect(b-21,y,42,base-y,inks[j])
            txt(b,y-10,f'{value:.{places}f}'+('%' if units=='%' else ''),14,700,inks[j],'middle')
        txt(x,583,label,19,600,dark,'middle')
        if units=='%':
            txt(x,609,' / '.join(z[a+'_solved'] for a in names)+' 条',15,400,muted,'middle')
        elif units=='J':
            txt(x,609,'共同成功 '+z['all_common']+' 条',15,400,muted,'middle')
        else:
            vals=[float(z[a+'_cpu_s']) for a in names]
            txt(x,609,f'较原版 {(vals[1]/vals[0]-1)*100:+.2f}%',15,400,muted,'middle')
    line(L,base,R,base,muted)
    txt(46,654,footer,16,400,muted)
    save(name)
def curve():
    rows=read('grid2401')
    assert len(rows)==2401
    data=[]
    for axis in (1,2):
        for a in range(36,85):
            v=[r for r in rows if int(r['tag'].split('_')[axis])==a]
            assert len(v)==49
            data.append(dict(scene=axis,A=a,feasible=sum(r['classification']=='feasible' for r in v),
                             **{u:sum(r[u]=='ok' for r in v) for u in names}))
        for k in names:
            assert sum(q[k] for q in data if q['scene']==axis)==sum(r[k]=='ok' for r in rows)
    with (root/'tables/grid_curve.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,list(data[0]),lineterminator='\n');w.writeheader();w.writerows(data)
    start('固定一个场景的任务构成，另一个场景有多少种组合可解？',
          '每场景 120 个请求，时限 19 ms。纵轴为另一个场景的 49 种取值中成功求解的组合数。',884)
    for a in range(2):
        block=data[a*49:(a+1)*49]
        y0=435+343*a
        txt(48,y0-265,'固定第'+('一' if a==0 else '二')+'场景的 A 类请求数',19,700)
        def X(n):return 82+21.5*(n-36)
        def Y(val):return y0-8*val
        for n in (36,37,38,64):
            rect(X(n)-10,y0-240,20,240,'#F2EBD8')
        for n in range(0,31,5):
            line(66,Y(n),1128,Y(n))
            txt(52,Y(n)+6,n,15,400,muted,'end')
        for n in range(36,85,2):
            txt(X(n),y0+24,n,14,500,dark,'middle')
        for idx in (2,0,1):
            key=names[idx]
            assert all(0<=r[key]<=30 for r in block)
            coords=' '.join(f"{X(r['A'])},{Y(r[key])}" for r in block)
            width,dash=[(3.2,'7 5'),(2.3,'none'),(5,'none')][idx]
            svg.append(f'<polyline points="{coords}" fill="none" stroke="{inks[idx]}" stroke-width="{width}" stroke-dasharray="{dash}" stroke-linejoin="round"/>')
            for r in block:
                x=X(r['A']);y=Y(r[key]);radius=[4,2.8,5][idx]
                svg.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{inks[idx]}"/>')
    txt(46,853,'浅色区域标记原三模块版没有局部候选的四种可行配比。曲线重合处代表解出的组合数相同。',16,400,muted)
    save('grid')
if __name__=='__main__':
    bars('coverage','四批输入的求解率','分母含已证实无解的输入。柱下依图例顺序列出求解数，去重后合并统计相同输入。',
         '前三批合计 950 条，网格为系统枚举。两部分有 100 条输入重复。','pct',1,'%',100,range(0,101,20),2)
    bars('overhead','平均 CPU 求解时间（毫秒）','每条输入在同一逻辑核上轮换三次，先取三轮平均，再对该批全部输入求平均。失败输入也计时。',
         '下方变化为统一候选版相对原三模块版的平均 CPU 时间变化。数值越小，开销越低。','cpu_s',1000,'ms',240,range(0,241,40),2)
    bars('energy','共同成功输入的平均能耗（焦耳）','每组只比较三版都求解成功的输入，柱从零开始。标注保留三位小数，便于分辨相近结果。',
         '统一候选版保留原有成功排程。新找回的输入没有原三模块版能耗，可在配对表中与 Bridge 精简版比较。','common_J',1,'J',40,range(0,41,10),3)
    curve()
    print('PASS four plots')

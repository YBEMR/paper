"""Editable SVGs. Units and labels are embedded; no external data or plotting service."""
import math
from pathlib import Path
from html import escape
P=Path(__file__).resolve().parent
TEAL='#00786c';BLUE='#386281';INK='#15384d';SOFT='#526e7e';GOLD='#bf631c';LINE='#dce7e8';PAPER='#f3f7f7'
class Svg:
    def __init__(self,w,h):
        self.a=[];self.w=w;self.h=h
        self.rect(0,0,w,h,'white')
    def rect(self,x,y,w,h,c,r=0):self.a.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c}"/>')
    def text(self,x,y,t,sz=12,c=INK,place='start',bold=0):
        self.a.append(f'<text x="{x}" y="{y}" font-size="{sz}" text-anchor="{place}" fill="{c}" font-weight="{650 if bold else 400}" font-family="Noto Sans CJK SC, sans-serif">{escape(str(t))}</text>')
    def line(self,x,y,u,v,c=LINE,w=1):self.a.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{c}" stroke-width="{w}"/>')
    def point(self,x,y,c,r=3.6):self.a.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" stroke="white" stroke-width="1"/>')
    def render(self,name):
        s=f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'+''.join(self.a)+'</svg>'
        (P/'charts'/(name+'.svg')).write_text(s)
        return '<div class="chart">'+s+'</div>'
def bars(mnames,vals,label,name):
    s=Svg(690,188)
    s.text(0,17,label,12.4,SOFT)
    for i,cap in enumerate(('两类任务','四类任务')):
        l=124+290*i;s.text(l+105,17,cap,13.6,INK,'middle',1)
        for q in (0,25,50):
            p=l+q*4.24;s.line(p,26,p,164,LINE,1);s.text(p,181,q,11.5,SOFT,'middle')
    for j,m in enumerate(mnames):
        y=38+28*j;co=TEAL if j==0 else BLUE
        s.text(0,y+4,m,12.6,co,'start',j==0)
        for i,arr in enumerate(vals):
            l=124+290*i;v=int(arr[j]);s.rect(l,y-7,212,14,'#edf3f4',1.8);s.rect(l,y-7,4.24*v,14,co,1.8)
            s.text(l+224,y+4,v,12.8,co,'start',1)
    return s.render(name)
def lines(name,title1,title2,xs,ys,domain,ticks,labels=None,legends=None,band=None):
    s=Svg(690,226)
    for i,(tit,ax,ys1,lohi,gr) in enumerate(zip((title1,title2),xs,ys,domain,ticks)):
        l=45+350*i;r=l+273;top=47;bot=196
        s.text(l-40,16,tit,13.7,INK,'start',1)
        if legends and legends[i]:
            for k,txt in enumerate(legends[i]):
                s.line(l-20+123*k,32,l-2+123*k,32,[TEAL,GOLD][k],2.6);s.text(l+5+123*k,36,txt,11.5,SOFT)
        else:top=34
        xx=lambda p:l+(r-l)*p/(len(ax)-1)
        yy=lambda q:bot-(bot-top)*(q-lohi[0])/(lohi[1]-lohi[0])
        for q in gr:
            y=yy(q);s.line(l,y,r,y);s.text(l-8,y+4,q,11.2,SOFT,'end')
        for k,txt in enumerate(ax):s.text(xx(k),bot+20,txt,11.7,INK,'middle')
        if band and band[i]:
            for k,(u,v)in enumerate(band[i]):
                s.line(xx(k),yy(u),xx(k),yy(v),'#9ccfc7',6)
        for j,array in enumerate(ys1):
            co=(TEAL,GOLD,BLUE)[j]
            for k in range(len(ax)-1):s.line(xx(k),yy(array[k]),xx(k+1),yy(array[k+1]),co,2.25)
            for k,v in enumerate(array):
                s.point(xx(k),yy(v),co,4.1)
                if labels and labels[i] and (k==0 or k==len(ax)-1):
                    coords='start' if k==0 else 'end'
                    s.text(xx(k)+(6 if k==0 else 0),yy(v)+(13 if k==0 and yy(v)<bot-14 and yy(array[1])<yy(v)-17 else -8),labels[i](v),11.4,co,coords,1)
    return s.render(name)

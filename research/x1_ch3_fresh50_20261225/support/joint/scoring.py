"""Adapters over the pinned solver. G = original. R = one start per map, U = keep its other starts."""
import sys,time,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec import *
from base import co,st,e,x,cm,px,formal,np,local,pf,four,additive,priority,local_trial,init,prepare4,save,certification
import policy
def wl(M,C):
    return (M.get('cert') or {}).get(C)
def start(c):
    cm.limit=c['limit_C']
    return (prepare4 if e.K==4 else formal.setup)(c)
class Layers:
    def __init__(self,menus,modes,j,H,cl,plant,ini,c):
        self.ms,self.md,self.j,self.H,self.cl,self.plant,self.ini,self.c=menus,modes,j,H,cl,plant,ini,c
        self.scores={};self.trials={}; self.gdone=False;self.last=[]
    def organize(self):
        if self.gdone:return
        self.gdone=True
        self.stages=[];reuse={}
        for m,d,counts in zip(self.ms,self.md,self.c['counts']):
            n=tuple(counts)
            if n not in reuse:
                vals=[additive.unit_score('G',q,d[q],self.c,self.plant,self.ini) for q in m]
                by=sorted(range(len(m)),key=lambda i:(round(vals[i],10),i))
                sets={};rep={}
                for i in by:
                    key=policy.signature(d[m[i]])
                    group=sets.setdefault(key,[])
                    group.append(i);rep[i]=group[0]
                reuse[n]=(n,m,d,vals,{v[0]:v for v in sets.values()},rep)
            self.stages.append(reuse[n])
    def trial(self,stage,i):
        n,m,d,vals,groups,rep=stage
        r=rep[i];key=(n,r)
        if key not in self.trials:
            a=local_trial(n,d[m[r]][:sum(n)],self.c,self.cl,self.ini,self.plant,True)
            self.trials[key]=a[0]*self.c['scene_s'] if a else float('inf')
        return self.trials[key]
    def scoreN(self,path):
        self.organize()
        return round(sum(self.trial(z,i) for z,i in zip(self.stages,path)),10)
    def beam(self,kind,width=384):
        self.organize();typ=kind[0];cap=int(kind[1:]);beam=[(0.,(),0.,0.,())]
        for z in self.stages:
            n,m,d,vals,groups,rep=z
            layer=[];num=0
            for h,group in groups.items():
                f=vals[h] if typ=='G' else self.trial(z,h)
                if not np.isfinite(f):continue
                num+=1
                if typ=='U':
                    seen=set()
                    for i in group:
                        u=d[m[i]].tobytes()
                        if u in seen:continue
                        seen.add(u);layer.append((i,f,vals[i],h))
                else:layer.append((h,f,0.,h))
                if num==cap:break
            children=[]
            for _,path,cost,g,sig in beam:
                for i,v,w,r in layer:
                    y=cost+v;new=path+(i,)
                    key=(round(y,10),round(g+w,10),new) if typ=='U' else (round(y,10),new)
                    children.append((key,new,y,g+w,sig+(r,)))
            children.sort(key=lambda a:a[0])
            if typ=='U' and len(children)>width:
                # Same assignment diversity as Exact. Ties are broken by the original G energy.
                used=set();first=[];others=[]
                for b in children:
                    if b[-1] in used:
                        if len(others)<width:others.append(b)
                    else:
                        used.add(b[-1]);first.append(b)
                        if len(first)==width:break
                beam=sorted(first+others[:width-len(first)],key=lambda a:a[0])
            else:beam=children[:width]
        return beam
    def pool(self,kind,lim=20,width=384):
        if not all(self.ms):return [],0
        if kind=='G':
            pol=st.TablePolicy()
            a,u=pol.map_candidates(self.ms,self.md,self.j,self.H,self.cl,self.plant,self.ini,self.c,lim,time.perf_counter()+600)
            return a,u['screen_attempts']
        beam=self.beam(kind,width)
        if kind[0]=='U':
            stream=((b[0][0],*b[1])for b in beam)
            pool,num=policy.screen(stream,self.ms,self.md,self.j,self.H,self.cl,cm.replay,max_checks=width)
            return policy.choose(pool,'unique',lim),num
        # One representative per assignment guarantees unique paths and distinct plans.
        pool=[];num=0
        for key,path,cost,_,sig in beam:
            num+=1
            u=np.concatenate([d[m[i]]for i,m,d in zip(path,self.ms,self.md)])
            p,ok=cm.replay(self.j,u,self.H,self.cl)
            if ok:pool.append(dict(score=key[0],path=path,plan=p))
            if len(pool)==lim:break
        return pool,num
    def rank(self,kind,nom,raw,cert,plans,paths,score,budget):
        safe=[k for k in raw if cert[k]['safe']]
        if not safe and nom!='always':
            order=sorted(raw,key=lambda k:(cert[k]['peak'],cert[k]['J'],k))
        elif nom=='always':
            order=raw # F order; U's first copy of each mapping precedes all duplicates
        elif nom=='score':
            if kind=='G':
                vals={k:self.scoreN(paths[k]) for k in safe}
                order=sorted(safe,key=lambda k:(vals[k],cert[k]['J'],k))
            elif kind[0]=='U':order=sorted(safe,key=lambda k:(score[k],cert[k]['J'],k))
            else:order=safe
        elif nom=='energy':order=sorted(safe,key=lambda k:(cert[k]['J'],k))
        elif nom=='table':
            p=st.TablePolicy();p.tab=None
            p.config={id(plans[k]):tuple(m[i] for m,i in zip(self.ms,paths[k])) for k in safe}
            vals={k:cert[k]['J']-p.potential(self.j,plans[k],10000*self.c['scene_s'],len(self.ms),None,px)for k in safe}
            order=sorted(safe,key=lambda k:(vals[k],k))
        else:raise ValueError(nom)
        ids=[];used=set()
        for k in order:
            m=cert[k]['mapping']
            if m in used:continue
            used.add(m);ids.append(k)
            if len(ids)==budget:break
        return ids

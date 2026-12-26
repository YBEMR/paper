"""The only changed solver stage is screen(). Each prefix is checked with the original event simulator."""
import sys,os,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['SIX']]
from suite import widths
import modes as old
from modes import cm,np,u,with_globals
import evaluate, maps
LIMIT=u.LIMIT
assert LIMIT==384 and u.PATHS==4
assert Path(maps.__file__).resolve().parent==Path(cm.__file__).resolve().parent

def retry(first,j,H,cl,row):
    # Same full-frequency retry on the first G combination as Unified.
    high=np.where(first<8,7,11)
    if np.any(high!=first):
        row['checks']+=1
        p,ok=cm.replay(j,high,H,cl)
        row['retried']=1
        row['boost']=int(ok)
        if ok:return [p]
    return []

def screen_for(width,carry):
    def screen(M,ms,md,j,H,cl,row):
        tic=time.process_time()
        M.organize()
        layers=[]
        for _,m,d,g,groups,_ in M.stages:
            layers.append([(i,m[i],d[m[i]]) for i in list(groups)[:8]])
        first=np.concatenate([layer[0][2] for layer in layers])
        def finish(plans):
            row['screen_s']=time.process_time()-tic
            return plans
        if width==0: # all local choices are irrevocable before the first replay
            row['checks']+=1
            p,ok=cm.replay(j,first,H,cl)
            return finish([p] if ok else retry(first,j,H,cl,row))

        # y = [8 temperatures relative to 35 C, constant 1, accumulated energy].
        # The fixed-inlet control resets only the eight temperatures before each step.
        initial=np.r_[M.ini,1.,0.]
        matrices={}
        beam=[((),initial,np.empty(0,np.int64),None)]
        row.update(partial=0,scored=0,levels=[],capped=0)
        for level,layer in enumerate(layers):
            last=(level==len(layers)-1)
            keep=min(width,u.PATHS) if last else width
            children=[]
            for i,q,segment in layer:
                if q not in matrices:
                    p,b=evaluate.average(q)
                    matrices[q]=maps.matrix(M.plant,p,b,M.c['scene_s'])
                for path,y,states,_ in beam:
                    z=matrices[q]@y
                    children.append((round(float(z[9]),10),path+(i,),z,states,segment))
            children.sort(key=lambda v:(v[0],v[1]))
            row['scored']+=len(children)
            beam=[]
            tried=0
            # Unchecked lower-ranked children cannot enter the retained top k.
            for cost,path,z,states,segment in children:
                if row['checks']+row['partial']>=LIMIT-int(not(last and beam)):
                    row['capped']=1
                    break
                v=np.concatenate((states,segment))
                p,ok=cm.replay(j[:len(v)],v,H,cl)
                row['checks' if last else 'partial']+=1
                tried+=1
                if ok:
                    if not carry:z[:8]=initial[:8]
                    beam.append((path,z,v,p))
                    if len(beam)==keep:break
            row['levels'].append([len(children),tried,len(beam)])
            if not beam:
                return finish(retry(first,j,H,cl,row))
        row['choice']=[list(a)for a,_,_,_ in beam]
        row['estimated_J']=[float(z[9]) for _,z,_,_ in beam]
        return finish([p for _,_,_,p in beam])
    return screen

old.solvers['Independent']=with_globals(u.solve,screen=screen_for(0,False))
for w in widths:
    for name,carry in [('State',True),('Fixed',False)]:
        old.solvers[name+str(w)]=with_globals(u.solve,screen=screen_for(w,carry))

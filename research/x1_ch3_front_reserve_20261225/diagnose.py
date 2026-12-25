"""Why the original 19 ms menu can be empty: enumerate all phases for one template.
This script does not provide inputs to the scheduler."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b
from method import s,np,px,local,cm,x,e
def main():
    b.check()
    e.config(2)
    n=tuple(b.origin.read(b.P/'cases.json')['N2_120_19_25']['counts'][1])
    j,H,idx,cl=local.context(n,190,400)
    count=s.single_class_counts(j,px.dur)
    window=min(int(j[-1,2]),H)-2-int(j[0,4])
    levels=(8500,9000,9500,10000)
    caps=(*levels,window)
    out=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(j,g,d,px.dur)
        if box is None:continue
        lo=np.maximum(box[0],np.asarray(n)-count[:,g])
        hi=np.minimum(box[1],count[:,d])
        if np.any(lo>hi):continue
        A,B,K,_,_=local.scan(np.asarray(n),g,d,lo,hi,px.dur,px.inc,np.array(caps),3,2)
        candidates={v[2] for v in local.rows(A[-1],B[-1],K[-1])[:2]}
        top=[]
        for i in range(len(levels)):
            top=sorted(top+local.rows(A[i],B[i],K[i]))[:3]
            candidates.update(v[2]for v in top)
        old=list(s.phased(sorted(candidates),n,g,d,lo,hi,window))
        assert not any(cm.replay(j,s.assignment(j,idx,v),H,cl)[1]for v in old)
        for q in range(int(lo[1]),int(hi[1])+1):
            good=[]
            for p in range(n[1]):
                v=(g,d,0,q,0,p,*n)
                if cm.replay(j,s.assignment(j,idx,v),H,cl)[1]:good.append(p)
            out.append(dict(gpu=g,dla=d,second_dla=q,previous_phases=[v[5]for v in old if v[3]==q],
                            passing_phases=good,middle_works=int(n[1]//2 in good)))
    b.write('phase_probe.csv',out)
    print('valid', [v for v in out if v['passing_phases']])
if __name__=='__main__':main()

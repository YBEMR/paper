"""Trace the change in one-second candidates for each two-task 25 ms input."""
import itertools
from run import CFG,formal,x,parent_record
from compare import write
from platform_four import np,px

def main():
    rows=[]
    for cid in CFG["two"]["tight_25"]:
        c=parent_record("two",cid)["case"]
        for scene,n in enumerate(c["counts"]):
            n=tuple(n);dl=10*c["deadline_ms"];tail=10*c["tail_ms"]
            j,_=formal.workload([n],1,dl,tail)
            total=[0,0];changed=empty=0
            for g,d in itertools.product(range(8),range(8,12)):
                box=x.deadline_box(j,g,d,px.dur);old=x.quotas(n,g,d,True)
                new=set() if box is None else x.quotas(n,g,d,True,box[:2])
                changed+=box is not None and (box[0]!=(0,0) or box[1]!=n)
                empty+=box is None
                total[0]+=len(old);total[1]+=len(new)
            old,new=[set(formal.menu(n,dl,tail,True,"E0",switch)) for switch in (False,True)]
            rows.append(dict(case=cid,scene=scene,requests_per_s=sum(n),empty_pairs=empty,
                 restricted_nonempty_pairs=changed,old_quota_vectors=total[0],new_quota_vectors=total[1],
                 old_retained=len(old),new_retained=len(new),added=len(new-old),removed=len(old-new)))
    write("menus_two.csv",rows)
if __name__=="__main__":main()

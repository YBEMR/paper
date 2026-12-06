"""Export the actual request intervals touching a representative hot heavy-to-light boundary."""
import base64
from tables import save
from experiment import OUT, formal, np, read, x


def main():
    r=read(OUT/"hot_8.json.gz")
    _,_,_,_,jobs,_=formal.setup(r["case"])
    key=r["methods"]["Proposed"]["winner"]
    packed=np.frombuffer(base64.b64decode(r["winner_modes_times"][key]),dtype="<u2").astype(np.int64).reshape(-1,3)
    start=jobs[:,0]+packed[:,1]
    end=start+packed[:,2]
    plan=np.column_stack([packed[:,0],start,end])
    assert x.schedule_hash(plan)==key
    cut=100000
    rows=[]
    for i in np.flatnonzero((jobs[:,0]<cut+400)&(end+2>cut-250)):
        freq=int(plan[i,0]); rel,k,dl,ps,pe=jobs[i]
        rows.append(dict(request=int(i),task=int(k),released_before=bool(rel<cut),
                         device="GPU" if freq<8 else "DLA",frequency_index=freq,
                         release_ms=(rel-cut)/10,deadline_ms=(dl-cut)/10,
                         pre_start_ms=(ps-cut)/10,pre_end_ms=(pe-cut)/10,
                         device_start_ms=(start[i]-cut)/10,device_end_ms=(end[i]-cut)/10,
                         post_end_ms=(end[i]+2-cut)/10))
    assert sum(r["released_before"] and r["post_end_ms"]>0 for r in rows)==5
    save("hot8_boundary_requests.csv",rows)


if __name__=="__main__":main()

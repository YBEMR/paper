"""Independent event-exponential check of selected extrema and all-plan legality/ref ledger."""
from repair import *

def main(name,label):
    v=next(x for x in json.load(open(D/'variants.json')) if x['name']==name);set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
    raw=json.load(open(D/'parent'/(name+'.json')));rec=next(x for x in raw['records'] if x['history']==label and x['rates']==[140,160]);j,H=px.make_jobs(rec['rates'],.5,40000);j=np.array(j);ini=np.array(rec['entry']);seen={};allrows=[];plans={};seedcount=0
    hj=np.array(cm.old['history_jobs']);histp=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in cm.old['history_plan']:histp[i]=[f,s,e]
    per={'warm':2600,'intermediate':2800}[label];validate(hj,histp,per,hp);hist=plant.history(hj,histp,per,6000000//per);assert hist['safe'] and max(abs(hist['entry']-ini))<1e-7
    def direct(L):
        tt,P,*_=L;z=np.r_[ini,1.,0.];tr=[z[:8].copy()];energy_by_node=np.zeros(8)
        for dt,row in zip(np.diff(tt),P):
            key=(int(dt),*row)
            if key not in seen:
                p=row[:8];b=row[8:]*plant.beta;M=np.zeros((10,10));M[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];M[:8,8]=p/plant.C;M[9,:8]=b;M[9,8]=p.sum()+.3;seen[key]=expm(M*(dt/10000))
            z=seen[key]@z;tr.append(z[:8].copy())
        tr=np.array(tr);return float(z[9]),float(35+tr[:,obs].max()),tr
    result={};sel=set()
    for suff in ['', '_block','_menu']:
        f=D/f'{name}_{label}{suff}.json';x=json.load(open(f));r=x['records'];plans.update(x['plans']);allrows+=r
        by={z['id']:z for z in r};assert set(by)==set(x['plans']);result[suff or 'local']=dict(unique=len(by),safe=sum(z['safe'] for z in by.values()),lowest_sample_C=min(z['peak'] for z in r),lowest_upper_C=min(z['upper'] for z in r));sel.update(min(r,key=lambda x:x[k])['id'] for k in ['peak','upper','J'])
    by={z['id']:z for z in allrows};assert set(by)==set(plans);referr=0;slackmin=100;checks=[];seedids={z['id'] for z in allrows if z['tag'] in ['original-seed','seed']};sel|=seedids
    for h,p0 in plans.items():
        p=np.array(p0,np.int64);validate(j,p,H,hp);L=ledger(j,p,H,hp);assert hashlib.sha256(p.tobytes()).hexdigest()==h;row=by[h];referr=max(referr,abs(L[2]-row['ref']));assert abs(L[2]-row['ref'])<1e-8 and L[3]==row['switches'];slackmin=min(slackmin,float(np.min(j[:,2]-p[:,2]-2)/10))
        if h in sel:
            J,T,tr=direct(L);assert abs(J-row['J'])<1e-7 and abs(T-row['peak'])<1e-6;checks.append(dict(id=h,energy_error=J-row['J'],peak_error=T-row['peak'],confirmed_peak_C=T))
    low=min(by.values(),key=lambda z:z['peak']);up=min(by.values(),key=lambda z:z['upper']);p=np.array(plans[low['id']],np.int64);L=ledger(j,p,H,hp);J,T,tr=direct(L);ix=np.searchsorted(L[0],40000,side='right')-1;temp=plant.mat(name,tuple(L[1][ix,:8]),tuple(L[1][ix,8:]),40000-int(L[0][ix]))[0]@np.r_[tr[ix],1.,0.];util=[]
    for a,b in [(0,40000),(40000,80000)]:
        row={}
        for u in range(2):
            ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,1])];overlap=lambda s,e:max(0,min(e,b)-max(s,a));active=sum(overlap(p[i,1],p[i,2]) for i in ids);sw=0;prev=hp[u]
            for i in ids:
                f,s,e=p[i]
                if f!=prev:sw+=overlap(s-5,s)
                prev=f
            row['gpu' if u==0 else 'dla']=dict(active_pct=100*active/(b-a),busy_and_switch_pct=100*(active+sw)/(b-a))
        util.append(row)
    # Quantify retained minimum and actual hotspot timing, not assume endpoint exactly continuous max.
    data=dict(variant=name,history=label,requests=len(j),results=result,unique_all=len(by),safe=sum(z['safe'] for z in by.values()),min_sample=low,min_upper=up,phase_boundary_peak_C=float(temp[obs].max()+35),initial_peak_C=float(35+ini[obs].max()),util=util,reference_error=referr,min_slack_ms=slackmin,history_entry_error=float(max(abs(hist['entry']-ini))),independent=checks)
    (D/f'{name}_{label}_verification.json').write_text(json.dumps(data,indent=2));print(name,'unique',len(by),'checked',len(checks),'min sample',low['peak'],'min upper',up['upper'],'util',util,'history err',data['history_entry_error'],flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2])

// Independent fixed-plan cross-check. Does not launch any search.
import {readFileSync} from "node:fs"
import {createHash} from "node:crypto"
import {gunzipSync} from "node:zlib"
import assert from "node:assert/strict"
import {fileURLToPath} from "node:url"
import {resolve,dirname} from "node:path"
const root=resolve(dirname(fileURLToPath(import.meta.url)),"..")
const read=p=>readFileSync(resolve(root,p),"utf8").replace(/^\uFEFF/,"")
const json=p=>JSON.parse(read(p))
const digest=matrix=>{
  const bytes=Buffer.alloc(matrix.length*matrix[0].length*8)
  let k=0
  for(const row of matrix) for(const v of row){bytes.writeBigInt64LE(BigInt(v),k);k+=8}
  return createHash("sha256").update(bytes).digest("hex")
}
const cases=json("algorithm/cases.json")
const datasets={
  profile:read("algorithm/engine/profile_x1.py").replaceAll("\r",""),
  hist:json("algorithm/engine/prior_history.json"),
  platform:json("algorithm/engine/variants.json"),
  four:json("algorithm/engine/four.json")
}
function replayPlan(cfg, datasets, old) {
  const arr=n=>Array(n).fill(0),mat=()=>arr(10).map(()=>arr(10))
  const eye=()=>mat().map((v,j)=>v.map((_,i)=>+(i===j)))
  const mul=(a,b)=>{let c=mat(); for(let i=0;i<10;i++)for(let j=0;j<10;j++)if(a[i][j])for(let k=0;k<10;k++)c[i][k]+=a[i][j]*b[j][k]; return c}
  const dot=(a,z)=>a.reduce((s,v,i)=>s+v*z[i],0),apply=(a,z)=>a.map(u=>dot(u,z))
  const norm=r=>r.reduce((s,v)=>s+Math.abs(v),0)
  function exp(A,h){
    let B=A.map(r=>r.map(x=>x*h)),L=Math.max(...B.map(norm)),n=Math.max(0,Math.ceil(Math.log2(L/.4)))
    B=B.map(r=>r.map(x=>x/2**n))
    let out=eye(),p=eye()
    for(let i=1;i<=16;i++){let t=mul(p,B);for(let j=0;j<10;j++)for(let k=0;k<10;k++)out[j][k]+=(p[j][k]=t[j][k]/i)}
    for(let i=0;i<n;i++)out=mul(out,out)
    return out
  }
  function solve(A,v){
    let a=A.map((r,i)=>[...r,v[i]])
    for(let i=0;i<8;i++){let d=a[i][i];for(let k=0;k<9;k++)a[i][k]/=d;for(let j=0;j<8;j++)if(i!==j){d=a[j][i];for(let k=0;k<9;k++)a[j][k]-=a[i][k]*d}}
    return a.map(r=>r[8])
  }
  const raw=datasets.profile, hist=datasets.hist, variant=datasets.platform.find(v=>v.name===cfg.plant)
  const param=key=>JSON.parse(raw.split('\n').find(r=>r.startsWith(key+'=np.array(')).split('np.array(')[1].slice(0,-1).replace(/\.(?=[\],])/g,'.0').replace(/([\[,])\./g,'$10.'))
  const fg=param("fg"),fd=param("fd")
  const clock=[...fg,...fd],rate=clock.map((f,i)=>i<8?(f-fg[0])/(fg[7]-fg[0]):(f-fd[0])/(fd[3]-fd[0]))
  const idle=rate.map((v,i)=>i<8?.3+.15*v:.125+.175*v),ib=rate.map((v,i)=>i<8?.004+.004*v:.003+.003*v),act=param('act'),bs=param('bs'),dur=param('dur')
  for(let i=0;i<2;i++)for(let j=8;j<12;j++){let w=variant[['VGG19_DLA_activity_factor','InceptionResNetV2_DLA_activity_factor'][i]];act[i][j]*=w;bs[i][j]=ib[j]+(bs[i][j]-ib[j])*w}
  const K=arr(8).map(()=>arr(8)),beta=variant.beta_factor,loc=[.375,.24375*variant.gpu_factor,.24375*variant.dla_factor,.20625,.2625]
  const C=[.05/.375,.05/.24375,.05/.24375,.05/.20625,.05/.2625,.5,19.956375,56.39000850616202]
  const ambient=cfg.ambient_C??35, amb=arr(8)
  for(let [i,j,r] of [...loc.map((v,i)=>[i,5,v]),[5,6,.275-(loc[1]+loc[2]-.4875)/25],[6,7,.4006722054380664*variant.external_R_factor]]){
    K[i][i]+=1/r; K[j][j]+=1/r; K[i][j]-=1/r; K[j][i]-=1/r
  }
  K[7][7]+=1/(2.27047583081571*variant.external_R_factor); amb[7]=(ambient-35)/(2.27047583081571*variant.external_R_factor)
  const entry=cfg.history_period!=null||cfg.entry_clock==="history_pair"?hist.pair:[0,8]
  const base=[.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0,.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0]
  const ops=new Map()
  function block(dt,p){
    const key=dt+"|"+p.join("|")
    if(ops.has(key))return ops.get(key)
    const A=mat()
    for(let i=0;i<8;i++){
      for(let j=0;j<8;j++)A[i][j]=((i===j?beta*p[8+i]:0)-K[i][j])/C[i]
      A[i][8]=(p[i]+amb[i])/C[i];A[9][i]=beta*p[8+i]
    }
    A[9][8]=p.slice(0,8).reduce((a,b)=>a+b,.3)
    let h=dt/10000,op={A,M:exp(A,h),coef:.5*h*Math.exp(h*Math.max(...A.slice(0,8).map(r=>norm(r.slice(0,8)))))}
    ops.set(key,op); return op
  }
  function ledger(jobs,plan,H){
    let events=new Map()
    function change(t,u,p,b=0){if(!events.has(t))events.set(t,arr(16));let r=events.get(t);r[u]+=p;r[8+u]+=b}
    function pulse(s,e,u,p,b=0){change(s,u,p,b);change(e,u,-p,-b)}
    for(let i=0;i<jobs.length;i++){
      let [,k,,s,e]=jobs[i],[f,x,y]=plan[i]
      pulse(s,e,0,1.3); pulse(x,y,f>=8?2:1,act[k][f],bs[k][f]-ib[f]); pulse(y,y+2,0,.85)
    }
    for(let u=0;u<2;u++){
      let g=entry[u]
      for(let [f,s] of plan.filter(v=>+(v[0]>=8)===u).sort((a,b)=>a[1]-b[1])){
        if(f!==g){pulse(s-5,s,1+u,.75);change(s,1+u,idle[f]-idle[g],ib[f]-ib[g]);g=f}
      }
    }
    change(0,0,0);change(H,0,0)
    let ticks=[...events.keys()].sort((a,b)=>a-b),p=base.slice()
    return ticks.slice(0,-1).map((t,i)=>{p=p.map((x,k)=>x+events.get(t)[k]);return [ticks[i+1]-t,p.map(x=>Math.round(x*1e12)/1e12)]})
  }
  let z=old.initial?[...old.initial,1,0]:[...solve(K.map((r,i)=>r.map((x,j)=>x-(i===j?beta*base[8+i]:0))),base.slice(0,8).map((x,i)=>x+amb[i])),1,0]
  if(!old.initial&&cfg.history_period){
    let p=[];for(let [i,,f,s,e] of hist.history_plan)p[i]=[f,s,e]
    let cycle=eye()
    for(let [dt,pw] of ledger(hist.history_jobs,p,cfg.history_period))cycle=mul(block(dt,pw).M,cycle)
    for(let k=0;k<Math.floor(6000000/cfg.history_period);k++)z=apply(cycle,z)
    z[9]=0
  }
  if(cfg.profile){
    const design=datasets.four,anc=design.xavier_latency_ms,eff=design.batch1_images_per_J_approx
    for(let k=2;k<4;k++){
      act[k]=[];bs[k]=[];dur[k]=[]
      for(let j=0;j<12;j++){let u=+(j>=8),last=u?11:7
        let fac=eff.VGG19/eff[design.task_names[k]]*anc[0][u]/anc[k][u]*(u?design.dla_activity_multiplier[cfg.profile]:1)
        act[k][j]=act[0][j]*fac; bs[k][j]=ib[j]+(bs[0][j]-ib[j])*fac;dur[k][j]=Math.ceil(10*anc[k][u]*Math.sqrt(dur[0][j]/dur[0][last]*dur[1][j]/dur[1][last])-1e-10)
      }
    }
  }
  let jobs=[],Kc=cfg.counts[0].length,H=cfg.scene_s*cfg.counts.length*10000+cfg.tail_ms*10
  cfg.counts.forEach((rates,t)=>rates.forEach((rate,k)=>{for(let i=0;i<rate*cfg.scene_s;i++){
    let rel=t*cfg.scene_s*10000+Math.ceil((Kc*i+k)*10000/(Kc*rate));jobs.push([rel,k,rel+cfg.deadline_ms*10])
  }}))
  jobs.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);let free=0
  for(let j of jobs){let s=Math.max(free,j[0]);free=s+3;j.push(s,free)}
  let plan=old.plan
  if(!plan&&old.packed_u16le){let bytes=Buffer.from(old.packed_u16le,"base64"),dv=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);plan=jobs.map((j,i)=>{let off=6*i,s=j[0]+dv.getUint16(off+2,true);return [dv.getUint16(off,true),s,s+dv.getUint16(off+4,true)]})}
  let initial=z.slice(0,8),ep=v=>35+Math.max(v[0],v[1],v[2],v[3],v[4],v[6]),event=ep(z),sample=event,upper=event,unc=0,count=0
  function certify(z,w,dt,p){
    const op=block(dt,p),lo=Math.max(ep(z),ep(w)),hi=lo+op.coef*Math.max(...op.A.slice(0,8).map(r=>Math.abs(dot(r,z))))
    sample=Math.max(sample,lo)
    if(hi<=cfg.limit_C-1e-7||dt<1/1024||lo>cfg.limit_C+1e-8){upper=Math.max(upper,hi);if(hi>cfg.limit_C-1e-7)unc++;return}
    let mid=apply(block(dt/2,p).M,z);certify(z,mid,dt/2,p);certify(mid,w,dt/2,p)
  }
  for(let [dt,p] of ledger(jobs,plan,H)){
    let next=apply(block(dt,p).M,z);event=Math.max(event,ep(next));certify(z,next,dt,p);z=next;count++
  }
  return {J:z[9],event,sample,upper,unc,count,plan,jobs,initial}
}
let cnt=0, maxJ=0
const packets=new Map()
for(const item of json("results/replay_index.json")){
  const [packet,key]=item.source.split("#")
  if(!packets.has(packet)){
    packets.set(packet,JSON.parse(gunzipSync(readFileSync(resolve(root,"../x1_ch3_progress_20261205",packet)))))
  }
  const source=packets.get(packet)[key]
  const a=replayPlan(cases[item.tag],datasets,source)
  assert.equal(digest(a.jobs),item.jobs_hash)
  assert.equal(digest(a.plan),item.winner)
  assert.equal(a.unc,0)
  const e=Math.abs(a.J-item.J)
  assert(e<1e-6 && Math.abs(a.upper-item.upper)<1e-6 && Math.abs(a.sample-item.sample)<1e-6)
  maxJ=Math.max(e,maxJ)
  cnt++
}
assert.equal(cnt,120)
console.log({cnt,maxJ})

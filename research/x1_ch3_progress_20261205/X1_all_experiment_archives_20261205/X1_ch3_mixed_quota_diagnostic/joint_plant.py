"""Inherited affine thermal integrator and joint model (copied class bodies)."""
from common import *
import common as cm,profile_x1 as px
from scipy.linalg import eigh
hp=np.array(old['pair'],dtype=np.int64)
act0=px.act.copy();bs0=px.bs.copy()
class Plant:
    def __init__(self,v):
        raise NotImplementedError("use JointPlant")
    def mat(self,model,p,b,dt):
        key=(dt,p,b)
        if key not in self.cache:
            b0=np.asarray(b)*self.beta;p0=np.asarray(p);bk=tuple(b0)
            if bk not in self.eig:
                A=(-self.K+np.diag(b0))/self.C[:,None];lam,V=eigh((-self.K+np.diag(b0))/(self.sq[:,None]*self.sq[None,:]));vv=np.linalg.solve(-A,np.ones(8));assert max(lam)<0 and min(vv)>0;self.eig[bk]=A,lam,V,vv
            A,lam,V,vv=self.eig[bk];h=dt/10000.;d=(p0+self.ambient)/self.sq;rhs=(p0+self.ambient)/self.C;ex=np.exp(lam*h);h1=np.expm1(lam*h)/lam;h2=(h1-h)/lam;w=lam*h;ix=np.abs(w)<1e-4;h2[ix]=h*h*(.5+w[ix]/6+w[ix]**2/24+w[ix]**3/120)
            E=(V*ex)@V.T;H=(V*h1)@V.T;H2=(V*h2)@V.T;M=np.zeros((10,10));M[:8,:8]=E*self.sq[None,:]/self.sq[:,None];M[:8,8]=(H@d)/self.sq;M[8,8]=M[9,9]=1;M[9,:8]=((b0/self.sq)@H)*self.sq;M[9,8]=(p0.sum()+.3)*h+(b0/self.sq)@H2@d;self.cache[key]=M,A,rhs,vv
        return self.cache[key]
    def idle(self,entry):
        p=np.array([.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0]);b=self.beta*np.array([.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0]);return np.linalg.solve(self.K-np.diag(b),p+self.ambient)
    def eval(self,L,ini):
        # use archived exact affine event evaluator and interval envelope; install only this plant's matrix binding
        cm.matrices=self.mat;px.matrices=self.mat
        v,tr=cm.evaluate(self.v[0],L,ini);v['hot']=bool(v['peak']>80+1e-8);return v,tr[-1]
    def history(self,hj,p,H,N):
        L=ledger(hj,p,H,hp);P=L[1];M=np.eye(9)
        for dt,z in zip(np.diff(L[0]),P):M=self.mat(self.v[0],tuple(z[:8]),tuple(z[8:]),int(dt))[0][:9,:9]@M
        idle0=self.idle(hp);first=(M@np.r_[idle0,1])[:8];assert np.all(first>=idle0-1e-9)
        prev=np.linalg.matrix_power(M,N-1)@np.r_[idle0,1.];v,end=self.eval(L,prev[:8]);v.update(entry_peak=float(max(end[obs])+35),entry=end,cycles=N,duration_s=N*H/10000);return v

def set_electrical(v):
    px.act[:]=act0;px.bs[:]=bs0
    for i,k in enumerate(('VGG19_DLA_activity_factor','InceptionResNetV2_DLA_activity_factor')):
        s=v[k];px.act[i,8:]=act0[i,8:]*s;px.bs[i,8:]=px.ib[8:]+(bs0[i,8:]-px.ib[8:])*s
    px.inc[:]=px.act*px.dur/10000.
    assert np.all(px.act>0) and np.all(px.bs>px.ib[None,:])
class JointPlant(Plant):
    def __init__(self,v):
        self.cfg=v;re=v['external_R_factor'];beta=v['beta_factor'];self.v=[v['name'],35,re,1,beta];self.C,_=px.thermal('sym');local=np.array([.375,.24375*v['gpu_factor'],.24375*v['dla_factor'],.20625,.2625]);rsp=.275-(local[1]+local[2]-2*.24375)/25;K=np.zeros((8,8))
        for a,b,r in [(i,5,r) for i,r in enumerate(local)]+[(5,6,rsp),(6,7,.4006722054380664*re)]:
            assert r>0;K[a,a]+=1/r;K[b,b]+=1/r;K[a,b]-=1/r;K[b,a]-=1/r
        K[7,7]+=1/(2.27047583081571*re);bm=beta*np.array([.004,max(px.bs[:,:8].max(),px.ib[:8].max()),max(px.bs[:,8:].max(),px.ib[8:].max()),0,0,0,0,0]);mineig=float(np.linalg.eigvalsh(K-np.diag(bm)).min());assert mineig>0
        assert min(np.r_[px.idle-15*beta*px.ib,(px.act+px.idle-15*beta*px.bs).ravel()])>0 and .6-15*beta*.004>0
        assert min((px.act-15*beta*(px.bs-px.ib)).ravel())>0
        H=np.linalg.inv(K);self.K=K;self.sq=np.sqrt(self.C);self.ambient=np.zeros(8);self.beta=beta;self.cache={};self.eig={}
        self.info={**v,'local_gpu_K_W':local[1],'local_dla_K_W':local[2],'R_spread_TTP':rsp,'mean_equal_K_W':H[:5,:5].sum()/25,'gpu_transfer_K_W':H[1,1]-H[1,2],'dla_transfer_K_W':H[2,2]-H[1,2],'slow_tau_s':1/np.linalg.eigvalsh(K/np.sqrt(self.C[:,None]*self.C[None,:])).min(),'min_feedback_eig':mineig,'high_DLA_to_GPU_active_energy_ratio':[(px.act[i,11]*px.dur[i,11])/(px.act[i,7]*px.dur[i,7]) for i in range(2)]}

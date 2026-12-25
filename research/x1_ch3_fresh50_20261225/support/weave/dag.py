from data_w import *
from functools import lru_cache
def allseq(src=tasks,init=(0,0),post=0,dur=(60,152)):
    @lru_cache(None)
    def v(i,g,h):
        if i>=len(src):return {0:1}
        r,k,d,p,a=src[i];out=collections.Counter()
        for u in range(k+1):
            e=max((g,h)[u],a)+(180 if u else dur[k])
            if post and abs(e-(h,g)[u])<2:e=(h,g)[u]+2
            if e+2>d:continue
            for q,n in (v(i+1,e,h) if u==0 else v(i+1,g,e)).items():
                out[q+u]+=n
        return dict(out)
    def gen(i,g,h,seq):
        if i>=len(src):
            yield seq;return
        r,k,d,p,a=src[i]
        for u in range(k+1):
            e=max((g,h)[u],a)+(180 if u else dur[k])
            if post and abs(e-(h,g)[u])<2:e=(h,g)[u]+2
            if e+2>d:continue
            ng,nh=(e,h)if u==0 else (g,e)
            if v(i+1,ng,nh):yield from gen(i+1,ng,nh,seq+str(u)*k)
    res=v(0,*init)
    return res,gen(0,*init,'')
if __name__=='__main__':
    for post in [0,1]:
        r,q=allseq(init=(post*5,post*5),post=post)
        print(post,r)
        for s in itertools.islice(q,10):print(s.count('1'),' '.join(s[j:j+7]for j in range(0,84,7)))
    for k in range(1,13):
        r,q=allseq(src=tasks[:k*10])
        v=next(q)
        print(k, r, ' '.join(v[j:j+7]for j in range(0,k*7,7)))

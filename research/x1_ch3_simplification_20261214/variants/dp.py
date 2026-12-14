import retime
original=retime.retime_dp
du=original.py_func
oldprefix=inspect.getsource(du)
i=oldprefix.index('        # Prefix')
ie=oldprefix.index('        for z in range(widths[i]):',i)
ii=oldprefix.index('                        val=pref[last,o]')
iii=oldprefix.index('                if np.isfinite(best):',ii)
# Store only the original residuals at each predecessor. No prefix minimum.
repl_1='''        if i>0:
            for o in range(nf):
                oldf=o+lo
                for z in range(widths[i-1]):
                    ee=starts[i-1]+z
                    oldv[z,o]=oldv[z,o]-idle[oldf]*ee/10000-ib[oldf]*I[ee]
'''
repl_2='''                        lowest=np.inf;idx=-1
                        for prev_z in range(last+1):
                            if oldv[prev_z,o]<lowest:
                                lowest=oldv[prev_z,o];idx=prev_z
                        val=lowest+idle[prevf]*s/10000+ib[prevf]*I[s]+.000375*(prevf!=f)
                        if val<best:best=val;bi=idx;of=o
'''
direct_dp=njit(source_variant(du,[(oldprefix[i:ie],repl_1),(oldprefix[ii:iii],repl_2)]))

@njit(inline='always')
def area(delta,lo,hi):
    ans=0.
    for it in range(lo+1,hi+1):
        ans+=delta[it]
    return ans
# Replace the origin in the two separable idle terms by the first possible completion of the previous job.
local_dp=njit(source_variant(du,[
 ('ib[oldf]*I[ee]', 'ib[oldf]*area(I,starts[i-1],ee)'),
 ('ib[entry]*I[s]', 'ib[entry]*area(I,0,s)'),
 ('                    for o in range(nf):\n                        prevf=', '                    part=area(I,starts[i-1],s)\n                    for o in range(nf):\n                        prevf='),
 ('ib[prevf]*I[s]', 'ib[prevf]*part'),
 ('(I[e]-I[s])','area(I,s,e)'),
 ('        e=starts[-1]+z\n        for f in range(lo,hi):','        e=starts[-1]+z\n        tail=area(I,e,H)\n        for f in range(lo,hi):'),
 ('(I[H]-I[e])','tail')],area=area))
local_retime=source_variant(retime.retime,[('np.cumsum(.5*(temp[:-1]+temp[1:])/10000)','(.5*(temp[:-1]+temp[1:])/10000)')],retime_dp=local_dp)
def dpatch(m):
 if m=='NoPrefix':return patch.object(retime,'retime_dp',direct_dp)
 if m=='NoCum':return patch.object(x,'retime',local_retime)
 return contextlib.nullcontext()
def testdp():
 seen=[]
 def capture(*args):
  if len(seen)==0:seen.append(args)
  return original(*args)
 with patch.object(retime,'retime_dp',capture):
  a=run_case('D1_25');checkref(a)
 v=seen[0]
 small=[q[:2] if i<3 else q for i,q in enumerate(v)]
 oa=original(*small);ob=direct_dp(*small)
 assert np.array_equal(oa[0],ob[0]) and oa[1]==ob[1]
 small[-1]=np.diff(small[-1],prepend=0.)
 oc=local_dp(*small)
 assert np.array_equal(oa[0],oc[0]) and abs(oa[1]-oc[1])<1e-9
 with dpatch('NoCum'): a2=run_case('D1_25')
 msg('warm DP',a2['winner']==a['winner'])
 trial(['D1_25','PLMI'],['Base','NoCum','NoPrefix'],dpatch,3,False)

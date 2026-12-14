"""No prefix recursion. Cache repeated, identical feasible-interval queries within one DP step."""
# Same predecessor residuals as the direct scan, same tie order, no sharing across cutoffs.
mem1='''        cached=np.full((B,nf),np.inf)
        where=np.full((B,nf),-2,np.int16)
'''+repl_1
mem2='''                        if where[last,o]==-2:
                            lowest=np.inf;idx=-1
                            for prev_z in range(last+1):
                                if oldv[prev_z,o]<lowest:
                                    lowest=oldv[prev_z,o];idx=prev_z
                            cached[last,o]=lowest;where[last,o]=idx
                        val=cached[last,o]+idle[prevf]*s/10000+ib[prevf]*I[s]+.000375*(prevf!=f)
                        if val<best:best=val;bi=where[last,o];of=o
'''
from types import FunctionType
# The four-task driver rebinds the model arrays after this module is loaded.
# Use the live retime module namespace, exactly as the reference dispatcher does.
scan_body=source_variant(du,[(oldprefix[i:ie],mem1),(oldprefix[ii:iii],mem2)])
assert du.__globals__ is retime.__dict__
cached_dp=njit(FunctionType(scan_body.__code__,retime.__dict__,'retime_dp'))
def scan_patch(arm):
 def checked(*args):
  assert int(np.max(args[0]))<retime.dur.shape[0]==retime.act.shape[0]==retime.bs.shape[0]
  counts_used['scan_calls']+=1
  return cached_dp(*args)
 return patch.object(retime,'retime_dp',checked)

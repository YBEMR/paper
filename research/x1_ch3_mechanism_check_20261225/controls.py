"""Compare standalone outputs with the frozen controls in the prior study."""
from io_check import *
if __name__=='__main__':
    check_files()
    L=Path(os.environ['X'])/'localstudy/standalone'
    checks=[]
    for src in read(PREV/'controls.csv'):
        tag=src['tag']
        d=json.loads(gzip.decompress((L/(tag+'.json.gz')).read_bytes()))
        for k in ['tag','winner','jobs_hash','local_hash','status','certs']:
            assert str(d[k])==src[k]
        err=abs(d['J']-float(src['J']))
        assert err<EPS
        checks.append(dict(tag=tag,J=d['J'],previous_J=src['J'],abs_error_J=err,winner=d['winner'],
            jobs_hash=d['jobs_hash'],local_hash=d['local_hash'],certs=d['certs']))
    assert len(checks)==3
    save('controls',checks)

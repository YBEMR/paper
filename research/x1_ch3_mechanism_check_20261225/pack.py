"""Lossless pack, split to keep individual archive files small."""
from io_check import *
def pack(mode):
    d=R/'raw'
    d.mkdir(exist_ok=True)
    for f in d.glob(mode+'*.jsonl.xz'):f.unlink()
    buf=[]
    index=0
    def emit(items):
        nonlocal index
        data=lzma.compress(b''.join(items),preset=4)
        if len(data)>440000 and len(items)>1:
            mid=len(items)//2
            emit(items[:mid])
            emit(items[mid:])
            return
        p=d/f'{mode}{index:02d}.jsonl.xz'
        assert lzma.decompress(data)==b''.join(items)
        p.write_bytes(data)
        index+=1
    for group in rows(mode):
        t=group['tag']
        buf.append(gzip.decompress((OUT/mode/(t+'.gz')).read_bytes())+b'\n')
        if len(buf)==70:emit(buf);buf=[]
    if buf:emit(buf)
    print(mode,index)
if __name__=='__main__':
    import sys
    check_files()
    for mode in sys.argv[1:] or ['batch','time']:pack(mode)

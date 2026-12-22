"""Read explicit AVC packet boundaries from the FFmpeg FLV byte stream."""
from common import *
import re
START=re.compile(rb'\x00\x00(?:\x00)?\x01(.)',re.DOTALL)
def nals(x):return [m[0]&31 for m in START.findall(x)]
def tags(f):
    b=exact(f,9)
    if not b.startswith(b'FLV'):raise ValueError('FLV header missing')
    x=exact(f,int.from_bytes(b[5:9],'big')-9+4)
    assert len(x)==int.from_bytes(b[5:9],'big')-5 and x[-4:]==bytes(4)
    yield 'HEADER',None,None,b+x,b''
    while True:
        h=exact(f,11)
        if not h:break
        assert len(h)==11
        n=int.from_bytes(h[1:4],'big');d=exact(f,n+4)
        assert len(d)==n+4 and int.from_bytes(d[n:],'big')==n+11
        raw=h+d
        if h[0]!=9:
            yield 'OTHER',None,None,raw,b'';continue
        pts=int.from_bytes(h[4:7],'big')+(h[7]<<24)
        body=d[:n];assert body[0]&15==7
        if body[1]==0:yield 'AVCC',pts,pts,raw,body[5:]
        elif body[1]==1:
            comp=int.from_bytes(body[2:5],'big',signed=True)
            yield 'AU',pts+comp,pts,raw,body[5:]
        else:yield 'END',pts,pts,raw,b''
def config(b):
    assert b[0]==1 and len(b)>7
    size=(b[4]&3)+1;units=[];off=6
    for _ in range(b[5]&31):
        n=int.from_bytes(b[off:off+2],'big');off+=2
        units.append(b[off:off+n]);off+=n
    count=b[off];off+=1
    for _ in range(count):
        n=int.from_bytes(b[off:off+2],'big');off+=2
        units.append(b[off:off+n]);off+=n
    assert {7,8}<={s[0]&31 for s in units if s}
    return size,units
def nalunits(b,size):
    off=0;out=[]
    while off<len(b):
        n=int.from_bytes(b[off:off+size],'big');off+=size
        x=b[off:off+n];assert n>0 and len(x)==n
        out.append(x);off+=n
    assert off==len(b)
    return out
def annex(N,P):
    ids={a[0]&31 for a in N}
    if 5 in ids and not {7,8}<=ids:N=[*P,*N]
    return b''.join(b'\x00\x00\x00\x01'+u for u in N)

import gzip,struct,sys
raw=gzip.open(sys.argv[1]).read(); p=4
def u32():
    global p; v=struct.unpack_from('<I',raw,p)[0]; p+=4; return v
n=u32(); names=[]
for _ in range(n):
    l=struct.unpack_from('<H',raw,p)[0]; p+=2; names.append(raw[p:p+l].decode()); p+=l
t=u32(); tiles=[]
for _ in range(t):
    tiles.append(struct.unpack_from('<iiII',raw,p)); p+=16
def vi(b,i):
    r=s=0
    while True:
        x=b[i]; i+=1; r|=(x&0x7f)<<s; s+=7
        if x<0x80: return r,i
for tx,ty,off,ln in tiles:
    b=raw[off:off+ln]; i=0; c,i=vi(b,i)
    print('tile',tx,ty,c)
    for _ in range(c):
        wid,i=vi(b,i); code=b[i]; sp=b[i+1]; i+=2; ni,i=vi(b,i); np_,i=vi(b,i)
        la=lo=0; pts=[]
        for _ in range(np_):
            a,i=vi(b,i); o,i=vi(b,i)
            a=(a>>1)^-(a&1); o=(o>>1)^-(o&1); la+=a; lo+=o; pts.append((la/1e6,lo/1e6))
        print(' ',wid,code,sp,names[ni-1] if ni else None,pts)

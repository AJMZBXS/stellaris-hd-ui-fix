import struct,zlib,numpy as np
def save(p,a):
    a=np.asarray(a,np.uint8); 
    if a.ndim==2: a=a[...,None].repeat(3,2)
    h,w,c=a.shape; raw=np.concatenate([np.zeros((h,1),np.uint8),a.reshape(h,-1)],1).tobytes()
    k=lambda t,d: struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
    open(p,'wb').write(b'\x89PNG\r\n\x1a\n'+k(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6 if c==4 else 2,0,0,0))+k(b'IDAT',zlib.compress(raw,5))+k(b'IEND',b''))
def load(p):
    d=open(p,'rb').read(); o=8; z=b''
    while o<len(d):
        n=struct.unpack_from('>I',d,o)[0]; t=d[o+4:o+8]
        if t==b'IHDR': w,h,bd,ct=struct.unpack_from('>IIBB',d,o+8)
        if t==b'IDAT': z+=d[o+8:o+8+n]
        o+=12+n
    c={0:1,2:3,6:4}[ct]; r=np.frombuffer(zlib.decompress(z),np.uint8).reshape(h,1+w*c); f=r[:,0]; x=r[:,1:].astype(np.int32).copy()
    out=np.zeros((h,w*c),np.int32); prev=np.zeros(w*c,np.int32)
    for y in range(h):
        l=x[y]
        if f[y]==0: cur=l
        elif f[y]==1: cur=np.cumsum(l.reshape(w,c),0).reshape(-1)&255
        elif f[y]==2: cur=(l+prev)&255
        else:
            v=l.tolist(); p2=[0]*c+prev.tolist(); v=[0]*c+v            # plain lists: numpy scalars are ten times slower here
            if f[y]==3:
                for i in range(c,len(v)): v[i]=(v[i]+(v[i-c]+p2[i])//2)&255
            else:
                for i in range(c,len(v)):
                    a=v[i-c]; b=p2[i]; e=p2[i-c]; pa=b-e; pb=a-e; pc=abs(pa+pb); pa=abs(pa); pb=abs(pb)
                    v[i]=(v[i]+(a if pa<=pb and pa<=pc else b if pb<=pc else e))&255
            cur=np.array(v[c:],np.int32)
        out[y]=cur; prev=cur
    return out.reshape(h,w,c).astype(np.uint8)
def tex(p):
    d=open(p,'rb').read()
    if p.endswith('.dds'):
        h,w=struct.unpack_from('<II',d,12); return np.frombuffer(d,np.uint8,w*h*4,128).reshape(h,w,4)   # BGRA
    idl=d[0]; w,h,bpp,desc=struct.unpack_from('<HHBB',d,12); a=np.frombuffer(d,np.uint8,w*h*bpp//8,18+idl).reshape(h,w,bpp//8); return a if desc&0x20 else a[::-1]

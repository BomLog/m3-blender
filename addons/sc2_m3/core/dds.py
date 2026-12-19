"""Deterministic BC1/BC3 DDS encoding, with linear/normal-aware mip filtering.

Input is top-down, scene-linear RGBA. Normal input uses RGB mapped from [-1,1].
Block endpoints use a principal-axis fit and palette least-squares refinement.
NumPy is supplied with Blender; no external texture executable is required.
"""
import struct
import numpy as np


def _srgb(value):
    return np.where(value<=.0031308,value*12.92,1.055*np.maximum(value,0)**(1/2.4)-.055)


def _normal(pixels):
    result=pixels.copy()
    for row in range(0,len(result),64):
        tile=result[row:row+64];vectors=tile[...,:3]*2-1
        length=np.linalg.norm(vectors,axis=-1,keepdims=True)
        vectors=np.divide(vectors,length,out=np.zeros_like(vectors),where=length>1e-8)
        vectors[...,2]=np.where(length[...,0]>1e-8,vectors[...,2],1.)
        tile[...,:3]=vectors*.5+.5
    return result


def _levels(pixels,normal=False):
    current=_normal(pixels) if normal else pixels
    yield current
    while max(current.shape[:2])>1:
        height,width=current.shape[:2];nh,nw=max(1,height//2),max(1,width//2)
        # Area integration includes odd edges rather than dropping the last row.
        ys=np.arange(nh)*height//nh;xs=np.arange(nw)*width//nw
        reduced=np.add.reduceat(np.add.reduceat(current,ys,axis=0),xs,axis=1)
        reduced/=np.diff(np.append(ys,height))[:,None,None]*np.diff(np.append(xs,width))[None,:,None]
        current=_normal(reduced) if normal else reduced
        yield current


def mipmaps(pixels,normal=False):
    return list(_levels(pixels.copy() if not normal else pixels,normal))


def _blocks(pixels):
    h,w=pixels.shape[:2]
    padded=np.pad(pixels,((0,(-h)%4),(0,(-w)%4),(0,0)),mode='edge')
    return padded.reshape((h+3)//4,4,(w+3)//4,4,4).transpose(0,2,1,3,4).reshape(-1,16,4)


def _pack565(rgb):
    rgb=np.rint(np.clip(rgb,0,1)*[31,63,31]).astype(np.uint16)
    return (rgb[...,0]<<11)|(rgb[...,1]<<5)|rgb[...,2]


def _unpack565(word):
    # Hardware decoders expand bit patterns, not floating point ratios.
    r=(word>>11)&31;g=(word>>5)&63;b=word&31
    return np.stack(((r<<3)|(r>>2),(g<<2)|(g>>4),(b<<3)|(b>>2)),axis=-1)/255.


def _colour(blocks,alpha=False):
    rgb=blocks[...,:3];transparent=(blocks[...,3]<.5) if alpha else np.zeros(rgb.shape[:2],bool)
    mask=~transparent;count=np.maximum(mask.sum(axis=1),1)
    mean=(rgb*mask[...,None]).sum(axis=1)/count[:,None]
    centered=(rgb-mean[:,None])*mask[...,None]
    covariance=np.einsum('bpi,bpj->bij',centered,centered)
    axis=np.linalg.eigh(covariance)[1][:,:,-1]
    projection=np.einsum('bpi,bi->bp',centered,axis)
    a=mean+axis*np.max(np.where(mask,projection,-1e6),axis=1)[:,None]
    b=mean+axis*np.min(np.where(mask,projection,1e6),axis=1)[:,None]
    cut=transparent.any(axis=1)
    for iteration in range(4):
        wa,wb=_pack565(a),_pack565(b)
        hi,lo=np.maximum(wa,wb),np.minimum(wa,wb)
        # BC3 always uses four-colour mode. Force opaque BC1 endpoints apart.
        hi=np.where((hi==lo)&~cut,np.minimum(hi.astype(np.uint32)+1,65535),hi).astype(np.uint16)
        lo=np.where((hi==lo)&~cut,np.maximum(lo.astype(np.int32)-1,0),lo).astype(np.uint16)
        w0,w1=np.where(cut,lo,hi),np.where(cut,hi,lo)
        c0,c1=_unpack565(w0),_unpack565(w1)
        palette=np.stack((c0,c1,(2*c0+c1)/3,(c0+2*c1)/3),axis=1)
        palette[cut,2]=(c0[cut]+c1[cut])/2;palette[cut,3]=0
        distance=((rgb[:,:,None,:]-palette[:,None,:,:])**2).sum(axis=-1)
        distance[cut,:,3]=1e9
        indices=distance.argmin(axis=2)
        indices[transparent]=3
        if iteration==3:break
        weights=np.array([1,0,2/3,1/3])[indices]
        weights[cut]=np.array([1,0,.5,0])[indices[cut]]
        v=(1-weights)*mask;u=weights*mask
        aa=(u*u).sum(1);bb=(v*v).sum(1);ab=(u*v).sum(1);det=aa*bb-ab*ab
        ar=(rgb*u[...,None]).sum(1);br=(rgb*v[...,None]).sum(1)
        good=det>1e-8
        a=c0.copy();b=c1.copy()
        a[good]=(ar[good]*bb[good,None]-br[good]*ab[good,None])/det[good,None]
        b[good]=(br[good]*aa[good,None]-ar[good]*ab[good,None])/det[good,None]
    words=(indices.astype(np.uint32)<<(2*np.arange(16,dtype=np.uint32))).sum(axis=1,dtype=np.uint32)
    output=np.empty((len(blocks),8),np.uint8)
    output[:,:2]=w0.astype('<u2').view(np.uint8).reshape(-1,2)
    output[:,2:4]=w1.astype('<u2').view(np.uint8).reshape(-1,2)
    output[:,4:]=words.astype('<u4').view(np.uint8).reshape(-1,4)
    return output


def _alpha(blocks):
    values=np.rint(np.clip(blocks[...,3],0,1)*255).astype(np.uint8)
    a=values.max(1);b=values.min(1)
    palette=np.stack([a,b]+[((7-i)*a.astype(float)+i*b.astype(float))/7 for i in range(1,7)],axis=1)
    indices=np.abs(values[:,:,None].astype(float)-palette[:,None,:]).argmin(2)
    bits=(indices.astype(np.uint64)<<(3*np.arange(16,dtype=np.uint64))).sum(1,dtype=np.uint64)
    output=np.empty((len(blocks),8),np.uint8);output[:,0]=a;output[:,1]=b
    output[:,2:]=bits.astype('<u8').view(np.uint8).reshape(-1,8)[:,:6]
    return output


def encode(pixels,format='BC3',mips=True,srgb=False):
    pixels=np.asarray(pixels,dtype=np.float32)
    if pixels.ndim!=3 or pixels.shape[2]!=4 or min(pixels.shape[:2])<1 or not np.isfinite(pixels).all():
        raise ValueError('DDS 需要有效的 RGBA 像素')
    if format not in ('BC1','BC3','BC3N','RGBA8'):raise ValueError('不支持的 DDS 压缩格式')
    normal=format=='BC3N';h,w=pixels.shape[:2]
    count=max(h,w).bit_length() if mips else 1
    levels=_levels(pixels,normal) if mips else iter([_normal(pixels) if normal else pixels])
    compressed=format!='RGBA8';block_bytes=8 if format=='BC1' else 16
    flags=0x1007|(0x80000 if compressed else 8)|(0x20000 if count>1 else 0)
    pitch=((w+3)//4)*((h+3)//4)*block_bytes if compressed else w*4
    header=struct.pack('<7I',124,flags,h,w,pitch,0,count)+bytes(44)
    if compressed:header+=struct.pack('<II4s5I',32,4,b'DXT1' if format=='BC1' else b'DXT5',0,0,0,0,0)
    else:header+=struct.pack('<8I',32,0x41,0,32,0xff0000,0xff00,0xff,0xff000000)
    header+=struct.pack('<5I',0x1000|(0x400008 if count>1 else 0),0,0,0,0)
    chunks=[b'DDS '+header]
    for level in levels:
        # Stream aligned block rows: never copy/reorder a whole large mip just
        # to feed the already bounded endpoint fitter. Byte order is unchanged.
        for row in range(0,len(level),64):
            tile=level[row:row+64].copy()
            if normal:tile=np.stack((np.ones(tile.shape[:2]),tile[...,1],np.zeros(tile.shape[:2]),tile[...,0]),axis=-1)
            elif srgb:tile[...,:3]=_srgb(tile[...,:3])
            tile=np.clip(tile,0,1)
            if not compressed:
                chunks.append(np.rint(tile[..., [2,1,0,3]]*255).astype(np.uint8).tobytes());continue
            blocks=_blocks(tile)
            for start in range(0,len(blocks),4096):
                batch=blocks[start:start+4096];color=_colour(batch,format=='BC1')
                chunks.append((np.concatenate((_alpha(batch),color),axis=1) if block_bytes==16 else color).tobytes())
    return b''.join(chunks)

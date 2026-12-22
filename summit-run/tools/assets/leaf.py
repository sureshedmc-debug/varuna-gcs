# Dense foliage cells from photographed sprigs. Cells 512px, atlas 4x2. RGB and alpha are stored apart.
import numpy as np, math, random, sys
from PIL import Image, ImageFilter, ImageEnhance
E='work/dl/ez/package/src/lib/assets/leaves/';OUT=sys.argv[1]
L={k:Image.open(E+k+'_color.png').convert('RGBA') for k in('ash','aspen','oak','pine')}
for k in L: L[k]=L[k].crop(L[k].getbbox())
N=1024;random.seed(4)
def put(C,im,x,y,h,deg,br=1.,sat=1.,w=1.):
    """place a sprig with its stem base at x,y (pixels), length h, leaning deg from vertical"""
    s=h/im.height;q=im.resize((max(1,int(im.width*s*w)),int(h)),Image.LANCZOS)
    rgb=q.convert('RGB');rgb=ImageEnhance.Color(rgb).enhance(sat);rgb=ImageEnhance.Brightness(rgb).enhance(br);q=Image.merge('RGBA',(*rgb.split(),q.split()[3]))
    D=int(h*2.4);T=Image.new('RGBA',(D,D));T.paste(q,(D//2-q.width//2,D//2-int(h)));T=T.rotate(-deg,Image.BICUBIC);C.alpha_composite(T,(int(x-D/2)+N,int(y-D/2)+N))
def new(): return Image.new('RGBA',(3*N,3*N))
def fin(C): return C.crop((N,N,2*N,2*N)).resize((512,512),Image.LANCZOS)
cells=[]
def shade(t): return .62+.5*t
# 0,1 conifer boughs: a drooping spray, base at bottom centre
for seed,wid,n in((1,.50,9),(2,.44,10)):
    random.seed(seed);C=new();im=L['pine']
    for i in range(n):
        t=i/(n-1);y=N*(.94-.72*t);h=N*(wid*(1-t)**.70+.10)
        for s in(-1,1):
            hh=h*random.uniform(.74,1.10);a=s*(58-16*t+random.uniform(-9,9));yy=y+random.uniform(-22,22);b=.50+.42*t+random.uniform(-.09,.09)
            # secondary twigs along the side shoot, then the shoot itself
            for f in(.34,.60):
                if hh<N*.17: continue
                px=N/2+hh*f*math.sin(math.radians(a));py=yy-hh*f*math.cos(math.radians(a))
                for e in(-1,1): put(C,im,px,py,hh*(.52-.30*f)*random.uniform(.8,1.15),a+e*random.uniform(30,46),b*.92,.80,.55)
            put(C,im,N/2,yy,hh,a,b+.10,.82,.42)
    put(C,im,N/2,N*.30,N*.28,random.uniform(-5,5),1.0,.85,.50);put(C,im,N/2,N*.99,N*.50,0,.42,.6,.16);put(C,im,N/2,N*.62,N*.42,0,.60,.7,.18)
    cells.append(fin(C))
# 2 pine tuft seen from the side: radiating sprigs
random.seed(7);C=new()
for i in range(30):
    a=random.uniform(-105,105);put(C,L['pine'],N/2+random.uniform(-.20,.20)*N,N*.70+random.uniform(-.10,.12)*N,N*random.uniform(.24,.44),a,.55+.5*i/30+random.uniform(-.08,.08),.72)
cells.append(fin(C))
def cluster(src,seed,n,lo,hi,sat=1.):
    random.seed(seed);C=new()
    for i in range(n):
        f=i/n;a=random.uniform(0,360);r=N*.23*math.sqrt(random.random());k=random.choice(src)
        h=N*random.uniform(lo,hi);b=a+random.uniform(-50,50);r*=1.25;put(C,L[k],N/2+r*math.sin(math.radians(a))-.5*h*math.sin(math.radians(b)),N/2-r*math.cos(math.radians(a))+.5*h*math.cos(math.radians(b)),h,b,(.46+.62*f)*random.uniform(.88,1.12),sat)
    return fin(C)
print([im.size for im in L.values()]);cells+= [cluster(['ash','ash','oak'],11,60,.24,.36,.80),cluster(['oak','oak','ash'],12,54,.24,.36,.78),cluster(['aspen'],13,70,.24,.34,.95)]
# 6 maple reds: aspen shifted to deep red
im=np.asarray(cluster(['aspen','aspen','oak'],14,70,.22,.33)).astype(float);l=im[...,:3]@[.3,.55,.15]
m=np.stack([l*.74+14,l*.34+4,l*.17+2],-1);r=np.dstack([np.clip(m,0,255),im[...,3]]).astype('uint8');cells.append(Image.fromarray(r,'RGBA'))
cells.append(cluster(['ash'],19,58,.24,.36,.72))
import os,json;AS=[]
for i in range(8):
    im=Image.open(f'work/ph/cells/{i}.png').convert('RGBA');g=np.asarray(im).astype(float)
    a=g[...,3];ys,xs=np.where(a>40);x0,x1,y0,y1=xs.min(),xs.max()+1,ys.min(),ys.max()+1;AS.append(round((x1-x0)/(y1-y0),3))
    rgb=g[...,:3];l=rgb@[.3,.59,.11];rgb=l[...,None]+(rgb-l[...,None])*(1.35 if i not in(5,6) else 1.1);rgb*=np.array([1.02,1.08,.86]) if i in(0,2,7) else 1.0;rgb*=1.12
    im=Image.fromarray(np.dstack([rgb.clip(0,255),a]).astype('uint8'),'RGBA').crop((x0,y0,x1,y1)).resize((500,500),Image.LANCZOS);q=Image.new('RGBA',(512,512));q.paste(im,(6,12));cells.append(q)
print('aspect',AS)
A=np.zeros((2048,2048,4),float)
for i,c in enumerate(cells):
    a=np.asarray(c).astype(float);y,x=(i//4)*512,(i%4)*512;a[:3,:,3]=0;a[:,:3,3]=0;a[:,-3:,3]=0;a[-1:,:,3]*=0 if i in(3,4,5,6,7) else 1;A[y:y+512,x:x+512]=a
# bleed colour outwards under transparent texels
rgb,al=A[...,:3].copy(),A[...,3]/255
for i in range(16):
    y,x=(i//4)*512,(i%4)*512;C=rgb[y:y+512,x:x+512];a=al[y:y+512,x:x+512];mean=(C*a[...,None]).sum((0,1))/a.sum();acc=C*a[...,None];w=a.copy();out=None
    for r in(2,6,18,50):
        f=lambda z:np.fft.irfft2(np.fft.rfft2(z)*np.exp(-2*(np.pi*r)**2*(np.fft.fftfreq(512)[:,None]**2+np.fft.rfftfreq(512)[None]**2)),(512,512));ww=f(w);cc=np.dstack([f(acc[...,k]) for k in range(3)])/np.maximum(ww,1e-4)[...,None]
        k=np.clip(ww*60,0,1)[...,None];out=cc*k+mean*(1-k) if out is None else out*kk+(cc*k+mean*(1-k))*(1-kk);kk=k if r==2 else np.maximum(kk,k)
    e=np.clip(a*1.5,0,1)[...,None];rgb[y:y+512,x:x+512]=C*e+out*(1-e)
Image.fromarray(np.clip(rgb,0,255).astype('uint8')).save(OUT+'/leaf.webp',quality=74,method=6);Image.fromarray((al*255).astype('uint8')).convert('RGB').save(OUT+'/leaf_a.webp',quality=60,method=6)
pv=Image.new('RGB',(2048,2048),(120,135,160));pv.paste(Image.fromarray(rgb.clip(0,255).astype('uint8')),(0,0),Image.fromarray((al*255).astype('uint8')));pv.resize((1400,1400)).save('work/leafpv.png')

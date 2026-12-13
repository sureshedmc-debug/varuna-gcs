import numpy as np, soundfile as sf, json
from scipy.signal import lfilter
SR=44100; D=55.0; N=int(SR*D); rs=np.random.default_rng(21)
bed=np.zeros(N); sfx=np.zeros(N)
def env(n,a,r):
    e=np.ones(n); a=min(n,int(a*SR)); r=min(n,int(r*SR))
    if a: e[:a]=np.linspace(0,1,a)
    if r: e[-r:]*=np.linspace(1,0,r)
    return e
def add(buf,st,sig,g=1.0):
    i=int(st*SR)
    if i<0: sig=sig[-i:]; i=0
    j=min(N,i+len(sig))
    if j>i: buf[i:j]+=sig[:j-i]*g
f=lambda m:440*2**((m-69)/12); noise=lambda n: rs.standard_normal(n)
# modern tech bed: Dm Bb F C pads + plucks + kick, lifts at chapter 2
ch=[[62,65,69],[58,62,65],[53,57,60],[60,64,67]]
for k in range(14):
    c=ch[k%4]; n=int(4.2*SR); tt=np.arange(n)/SR; s=np.zeros(n)
    for m in c+[c[0]-12]:
        for d in (-0.1,0.1): s+=np.sin(2*np.pi*f(m)*(1+d/100)*tt)+0.15*np.sin(4*np.pi*f(m)*tt)
    add(bed,k*4,s*env(n,1.0,1.4),0.013)
    for q in range(16):
        m=c[q%3]+(24 if q%4==3 else 12); n2=int(0.3*SR); t2=np.arange(n2)/SR
        add(bed,k*4+q*0.25,np.sin(2*np.pi*f(m)*t2)*np.exp(-t2*14),0.012 if k*4<17 else 0.02)
for b in np.arange(0,D-0.5,0.5):
    n2=int(0.3*SR); t2=np.arange(n2)/SR; kick=np.sin(2*np.pi*(50+90*np.exp(-t2*30))*t2)*np.exp(-t2*9)
    add(bed,b,kick,0.04 if b<17 else 0.08)
    if b>=17 and int(b*2)%2==1: n3=int(0.05*SR); add(bed,b,lfilter([1,-1],[1],noise(n3))*np.exp(-np.arange(n3)/SR*70),0.025)
def whoosh(at,dur=0.5,g=0.3):
    n=int(dur*SR); tt=np.arange(n)/SR; y=lfilter([0.15],[1,-0.85],noise(n))*np.sin(np.pi*tt/dur)**2; add(sfx,at-dur*0.5,y,g)
def boom(at,g=0.4): n=int(1.8*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*(36+40*np.exp(-tt*6))*tt)*np.exp(-tt*2.2),g)
def riser(at,dur=1.2,g=0.08):
    n=int(dur*SR); tt=np.arange(n)/SR; ph=2*np.pi*np.cumsum(200+1700*(tt/dur)**2)/SR; add(sfx,at-dur,(np.sin(ph)*0.3+lfilter([0.1],[1,-0.9],noise(n)))*(tt/dur)**2,g)
def blip(at,fr=1800,d=0.06,g=0.08): n=int(d*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*fr*tt)*env(n,0.004,0.03),g)
def ticks(a,b,rate,g=0.05):
    for x in np.arange(a,b,1/rate): blip(x,2600,0.015,g)
def hum(a,b,g):  # jet cabin roar
    n=int((b-a)*SR); y=lfilter([0.02],[1,-0.985],noise(n))*3+0.3*lfilter([0.1],[1,-0.9],noise(n)); add(sfx,a,y*env(n,0.4,0.4),g)
def laser(at,g=0.08): n=int(0.35*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*(2400-1800*tt/0.35)*tt)*np.exp(-tt*8),g)
def shimmer(at,dur,g,f0=2400):
    n=int(dur*SR); tt=np.arange(n)/SR; y=sum(np.sin(2*np.pi*(f0*(1+0.5*k))*tt+k) for k in range(4))*np.exp(-tt*4); add(sfx,at,y*env(n,0.01,0.2),g)
CUTS=[2.7,5.67,11.47,17.04,18.2,21.92,26.56,32.0,37.49,41.83,45.63,48.51]
for c in CUTS: whoosh(c,0.45,0.22); boom(c,0.12)
boom(0.05,0.45); hum(0,5.67,0.05); hum(21.92,26.56,0.04); hum(32,37.49,0.035); hum(48.51,55,0.04)
ticks(0.2,1.3,22)                       # altitude counter
for a in (3.2,3.5): blip(a,1500,0.07,0.09)   # tags pop
for k in range(3): blip(7.1+k*2.4,1100,0.1,0.07); blip(8.3+k*2.4,900,0.1,0.06)  # slow GEO ping
riser(13.6,1.2,0.09); shimmer(13.6,0.8,0.05)        # 65x
riser(17.04,1.4,0.1); boom(17.04,0.4)                # launch
ticks(18.3,19.7,25)                                  # 7,000 counter
shimmer(23.4,0.8,0.04)                               # antenna glow
for k in range(10): blip(27+k*0.45,2000+200*(k%3),0.03,0.04)   # array elements
blip(34.6,2400,0.12,0.12); shimmer(34.6,0.6,0.06)    # handoff
for i in range(4): laser(38.3+i*0.35)
for i in range(5): blip(42.3+i*0.3,1600+i*150,0.05,0.07)       # chain
ticks(45.83,46.83,25); riser(48.51,1.3,0.09)
m=max(np.abs(bed).max(),1e-6); bed=bed/m*0.5
out=bed+np.clip(sfx,-1,1)*0.9
sf.write('star/bed.wav',np.clip(out,-1,1).astype(np.float32),SR); print('star ok')

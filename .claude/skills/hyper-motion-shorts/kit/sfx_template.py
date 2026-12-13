import numpy as np, soundfile as sf
from scipy.signal import lfilter
SR=44100; D=56.3; N=int(SR*D); rs=np.random.default_rng(13)
bed=np.zeros(N); sfx=np.zeros(N)
import json as _j
_st=[x['start'] for x in _j.load(open('rocket/timing.json'))['segs']]
S=_st+[D]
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
# music: Am F C G, beat lifts in micro section, drops at short circuit
ch=[[57,60,64],[53,57,60],[48,52,55],[55,59,62]]
for k in range(16):
    c=ch[k%4]; n=int(4.3*SR); tt=np.arange(n)/SR; s=np.zeros(n)
    for m in c+[c[0]-12]:
        for d in (-0.12,0.12): s+=np.sin(2*np.pi*f(m)*(1+d/100)*tt)+0.2*np.sin(4*np.pi*f(m)*tt)
    add(bed,k*4,s*env(n,1.2,1.4),0.014 if k*4<100 else 0.02)
    for q in range(8):
        m=c[q%3]+(24 if q%2 else 12); n2=int(0.45*SR); t2=np.arange(n2)/SR
        add(bed,k*4+q*0.5,np.sin(2*np.pi*f(m)*t2)*np.exp(-t2*8),0.018 if k*4<34 else 0.028)
for b in np.arange(0,D,0.5):
    n2=int(0.3*SR); t2=np.arange(n2)/SR; kick=np.sin(2*np.pi*(50+90*np.exp(-t2*30))*t2)*np.exp(-t2*9)
    g=0.045 if b<35 else (0.09 if b<55.9 else 0.06)
    if 47.9<=b<48.4: g=0
    add(bed,b,kick,g)
    if b>=39.9 and int(b*2)%2==1: n3=int(0.06*SR); add(bed,b,lfilter([1,-1],[1],noise(n3))*np.exp(-np.arange(n3)/SR*60),0.03)
def whoosh(at,dur=0.5,g=0.35):
    n=int(dur*SR); y=lfilter([0.08],[1,-0.92],noise(n))*np.sin(np.linspace(0,np.pi,n))**2; add(sfx,at-dur*0.8,y,g)
def thud(at,g=0.4,fr=110):
    n=int(0.35*SR); tt=np.arange(n)/SR
    add(sfx,at,np.sin(2*np.pi*fr*tt*(1-0.3*tt))*np.exp(-tt*16)+0.25*lfilter([0.3],[1,-0.7],noise(n))*np.exp(-tt*35),g)
def click(at,g=0.25): n=int(0.05*SR); add(sfx,at,lfilter([1,-0.9],[1],noise(n))*np.exp(-np.arange(n)/SR*90),g)
def beep(at,fr=1500,d=0.08,g=0.1): n=int(d*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*fr*tt)*env(n,0.005,0.03),g)
def hiss(a,b,g,col):
    n=int((b-a)*SR); y=lfilter([1-col],[1,-col],noise(n)) if col>0 else lfilter([1,-0.95],[1],noise(n)); add(sfx,a,y*env(n,0.1,0.2),g)
def motor(a,b,f0,f1,g,ramp=0.6):
    n=int((b-a)*SR); tt=np.arange(n)/SR; fr=f0+(f1-f0)*np.clip(tt/ramp,0,1); ph=2*np.pi*np.cumsum(fr)/SR
    y=sum(np.sin(ph*h+h)/h for h in (1,2,3,4,6))+0.5*lfilter([0.2],[1,-0.8],noise(n)); add(sfx,a,y*env(n,0.15,0.3),g)
def drip(at,g=0.15):
    n=int(0.12*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*(900+1400*tt/0.12)*tt)*np.exp(-tt*40),g)
def crackle(a,b,rate,g):
    for _ in range(int((b-a)*rate)):
        t0=rs.uniform(a,b); n=int(rs.uniform(0.004,0.02)*SR); add(sfx,t0,lfilter([1,-0.97],[1],noise(n))*np.exp(-np.arange(n)/SR*200),g*rs.uniform(0.3,1))



for c in S[1:-1]: whoosh(c,0.45,0.22)
def shimmer(at,dur,g,f0=2400):
    n=int(dur*SR); tt=np.arange(n)/SR; y=sum(np.sin(2*np.pi*(f0*(1+0.5*k))*tt+k) for k in range(4))*np.exp(-tt*4); add(sfx,at,y*env(n,0.01,0.2),g)
def hum(a,b,g,f=110):
    n=int((b-a)*SR); tt=np.arange(n)/SR; y=np.sin(2*np.pi*f*tt)+0.5*np.sin(2*np.pi*f*2.01*tt)+0.3*lfilter([0.02],[1,-0.98],noise(n)); add(sfx,a,y*env(n,0.4,0.4),g)
L=lambda i,f: S[i]+(S[i+1]-S[i])*f
def roar(a,b,g):
    n=int((b-a)*SR); tt=np.arange(n)/SR; lo=lfilter([0.02],[1,-0.98],noise(n)); mid=lfilter([0.15],[1,-0.85],noise(n))
    crk=np.zeros(n)
    for _ in range(int((b-a)*25)):
        i=rs.integers(0,max(1,n-800)); crk[i:i+800]+=lfilter([1,-0.97],[1],noise(800))*np.exp(-np.arange(800)/SR*150)*rs.uniform(0.2,1)
    y=lo*3+mid*0.8+crk*0.4; y*=1+0.15*np.sin(2*np.pi*7*tt); add(sfx,a,y*env(n,0.25,0.4),g)
def puff(at,g=0.12): n=int(0.18*SR); add(sfx,at,lfilter([1,-0.6],[1],noise(n))*env(n,0.01,0.12),g)
roar(0.3,3.6,0.35); thud(3.65,0.6,60); hiss(3.7,S[1],0.04,0.6)
thud(L(1,0.15),0.5,90); click(L(1,0.16),0.3); roar(L(1,0.35),S[2],0.08)
for k in range(10): puff(L(2,0.1)+k*0.35)
roar(L(3,0.05),S[4],0.3)
for k in range(4): thud(L(4,0.28)+k*0.06,0.18,140); click(L(4,0.3)+k*0.06,0.15)
hiss(S[4],S[5],0.03,0.7)
roar(L(5,0.15),L(5,0.85),0.32); crackle(L(5,0.2),L(5,0.85),40,0.06)
for k in range(12): beep(L(6,0.1)+k*0.35,1500+(k%3)*200,0.05,0.05)
hiss(S[6],S[7],0.03,0.7)
beep(L(7,0.25),880,0.2,0.07); roar(L(7,0.25),S[8],0.35)
roar(S[8],S[9],0.3); thud(L(8,0.3),0.3,120); click(L(8,0.32),0.25)
roar(S[9],S[9]+1.6,0.4); thud(S[9]+1.65,0.7,55); hiss(S[9]+1.7,S[10],0.06,0.6)
shimmer(L(10,0.2),1.5,0.06,1200); hum(S[10],S[11],0.03,80)
whoosh(S[11],0.9,0.4); thud(S[11]+0.2,0.5,55)
# --- cinematic layer ---
def _riser(at,dur=1.2,g=0.08):
    n=int(dur*SR); tt=np.arange(n)/SR; ph=2*np.pi*np.cumsum(200+1600*(tt/dur)**2)/SR
    y=(np.sin(ph)*0.3+lfilter([0.1],[1,-0.9],noise(n)))*(tt/dur)**2; add(sfx,at-dur,y,g)
def _boom(at,g=0.3):
    n=int(1.6*SR); tt=np.arange(n)/SR; add(sfx,at,np.sin(2*np.pi*(38+30*np.exp(-tt*6))*tt)*np.exp(-tt*2.2),g)
for _c in S[1:-1]: _boom(_c,0.16)
_boom(0.3,0.45); _riser(S[1],1.0,0.07); _riser(S[-2],1.5,0.1)

m=max(np.abs(bed).max(),1e-6); bed=bed/m*0.5
out=bed+np.clip(sfx,-1,1)*0.9
sf.write('rocket/bed.wav',np.clip(out,-1,1).astype(np.float32),SR)
print('ok')

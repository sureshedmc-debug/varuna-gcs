import numpy as np
from PIL import Image
R='work/ph/tex/';O='assets/'
def L(f): return np.asarray(Image.open(R+f).convert('RGB')).astype(float)
def tone(a,sat,mean,gain=1.): # keep detail, set saturation and mean colour
    l=(a@[.3,.59,.11])[...,None];a=l+(a-l)*sat;a=a/a.mean((0,1))*np.array(mean,float);m=np.array(mean,float);return m+(a-m)*gain
def flat(a,r=90): # remove large-scale brightness so tiling is not visible
    f=np.fft.rfft2(a.mean(2));k=np.exp(-2*(np.pi*r)**2*(np.fft.fftfreq(a.shape[0])[:,None]**2+np.fft.rfftfreq(a.shape[1])[None]**2));b=np.fft.irfft2(f*k,a.shape[:2]);return a*(b.mean()/np.maximum(b,8))[...,None]
def sv(a,n,q): Image.fromarray(a.clip(0,255).astype('uint8')).save(O+n+'.webp',quality=q,method=6)
def nr(k,a):
    n=np.asarray(Image.open(R+a+'_n.jpg').convert('RGB').resize((512,512),Image.LANCZOS)).copy();n[...,2]=np.asarray(Image.open(R+a+'_r.jpg').convert('L').resize((512,512),Image.LANCZOS));Image.fromarray(n).save(O+k+'_n.webp',quality=68,method=6)
sv(tone(flat(L('forrest_ground_01_d.jpg')),.85,(88,76,52),1.15),'litter',56);nr('litter','forrest_ground_01')
sv(tone(flat(L('leafy_grass_d.jpg')),1.0,(92,96,54),1.15),'grass',54)
sv(tone(flat(L('rock_face_03_d.jpg')),.35,(128,124,114),1.15),'rock',56);nr('rock','rock_face_03')
sv(tone(L('asphalt_04_d.jpg'),.4,(92,92,92),1.0),'asphalt',56);nr('asphalt','asphalt_04')
sv(tone(flat(L('concrete_wall_003_d.jpg')),.25,(150,147,138),.8),'concrete',52)
W=Image.new('RGB',(5*300,300))
for i,k in enumerate(['litter','grass','rock','asphalt','concrete']): W.paste(Image.open(O+k+'.webp').resize((296,296)),(i*300,0))
W.save('work/graded.png')

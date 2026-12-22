import sys,numpy as np
sys.path.insert(0,'work');from skypv import hdr
from PIL import Image,ImageFilter,ImageEnhance
R='work/ph/';O='assets/'
job=sys.argv[1]
if job=='sky':
    I=hdr(R+'sky/evening_road_01_puresky.hdr') if len(sys.argv)<3 else hdr(R+'sky4k.hdr');h,w,_=I.shape;top=I[:int(h*.5)] # upper half: zenith to horizon
    l=top.sum(2);print(top.shape,'median',np.median(l),'p99',np.percentile(l,99))
    # store sqrt-encoded, range 0..6 of median-normalised radiance
    J=top/np.median(top.mean(2));J=np.clip(np.sqrt(J/8),0,1);im=Image.fromarray((J*255+.5).astype('uint8'));im=im.resize((3072,768),Image.LANCZOS);im.save(O+'sky.webp',quality=80,method=6)
else:
    T={'litter':'brown_mud_leaves_01','grass':'leafy_grass','rock':'cliff_side','moss':'mossy_rock','asphalt':'asphalt_02','concrete':'concrete_wall_003'}
    for k,a in T.items():
        d=Image.open(f'{R}tex/{a}_d.jpg').convert('RGB');n=np.asarray(Image.open(f'{R}tex/{a}_n.jpg').convert('RGB').resize((512,512),Image.LANCZOS)).copy();r=np.asarray(Image.open(f'{R}tex/{a}_r.jpg').convert('L').resize((512,512),Image.LANCZOS))
        n[...,2]=r;d.save(f'{O}{k}.webp',quality=58,method=6);Image.fromarray(n).save(f'{O}{k}_n.webp',quality=68,method=6);print(k,np.asarray(d).mean((0,1)).round())
    for k,a in(('bark0','bark_brown_02'),('bark2','bark_willow')): Image.open(f'{R}tex/{a}_d.jpg').convert('RGB').resize((512,512),Image.LANCZOS).save(f'{O}{k}.webp',quality=62,method=6)
    b=Image.open('work/dl/ez/package/src/lib/assets/bark/birch_color_1k.jpg').convert('RGB').resize((512,512),Image.LANCZOS);b.save(O+'bark1.webp',quality=62,method=6)
    for i in(1,2):
        import glob
        f=[g for g in glob.glob(f'{R}mod/rock_moss_set_0{i}/textures/*diff*')][0];g=[g for g in glob.glob(f'{R}mod/rock_moss_set_0{i}/textures/*nor*')][0]
        Image.open(f).convert('RGB').save(f'{O}stone{i}.webp',quality=55,method=6);Image.open(g).convert('RGB').resize((512,512),Image.LANCZOS).save(f'{O}stone{i}_n.webp',quality=66,method=6)

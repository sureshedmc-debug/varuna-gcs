import numpy as np,glob,re
from PIL import Image
def hdr(p):
    b=open(p,'rb').read();i=b.index(b'\n\n')+2;j=b.index(b'\n',i);h,w=map(int,re.findall(rb'\d+',b[i:j]));p=j+1;o=np.zeros((h,w,4),np.uint8);a=np.frombuffer(b,np.uint8)
    for y in range(h):
        p+=4
        for c in range(4):
            x=0
            while x<w:
                n=int(a[p]);p+=1
                if n>128: o[y,x:x+n-128,c]=a[p];p+=1;x+=n-128
                else: o[y,x:x+n,c]=a[p:p+n];p+=n;x+=n
    return o[...,:3].astype(np.float32)*np.exp2(o[...,3:].astype(np.float32)-136)
if __name__=='__main__':
    F=sorted(glob.glob('work/ph/sky/*.hdr'));W=Image.new('RGB',(1400,4*262))
    for i,f in enumerate(F):
        I=hdr(f);l=I.sum(2);y,x=np.unravel_index(l.argmax(),l.shape);print(f.split('/')[-1],I.shape,'sun az %.0f el %.0f max %.0f'%(x/1024*360,90-y/512*180,l.max()));J=I[:285]/np.percentile(l,60)*1.6;J=np.clip((J/(1+J*.55))**(1/2.2),0,1);W.paste(Image.fromarray((J*255).astype('uint8')).resize((695,258)),((i%2)*700,(i//2)*262))
    W.save('work/skies.png')

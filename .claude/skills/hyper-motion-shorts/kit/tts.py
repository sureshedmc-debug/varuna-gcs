import sys, json, numpy as np, soundfile as sf
from kokoro_onnx import Kokoro
k=Kokoro("../tts/kokoro.onnx","../tts/voices.bin")
d=json.load(open(sys.argv[1])); out_dir=sys.argv[2]
lines=d["lines"]; gaps=d["gaps"]; sp=d.get("speed",1.05)
sr=24000; t=0.35; audio=[np.zeros(int(0.35*sr))]; out=[]
for i,l in enumerate(lines):
    s,sr=k.create(l,voice="am_michael",speed=sp,lang="en-us")
    out.append({"i":i,"start":round(t,3),"dur":round(len(s)/sr,3)})
    audio+=[s,np.zeros(int(gaps[i]*sr))]; t+=len(s)/sr+gaps[i]
sf.write(out_dir+"/vo.wav",np.concatenate(audio),sr)
json.dump({"total":round(t,3),"segs":out},open(out_dir+"/timing.json","w"),indent=1)
for o in out: print(o)
print(round(t,2))

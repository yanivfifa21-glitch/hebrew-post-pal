# beat grid that follows tempo drift: Viterbi over (tempo) between beats on onset strength
import subprocess,sys,numpy as np
n=sys.argv[1]; sr=12000; fps=200
def dec(af): return np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",f"in/{n}.mp3","-vn","-af",af,"-ac","1","-ar",str(sr),"-f","f32le","-"],capture_output=True).stdout,np.float32)
def ons(x,g=100):
    m=np.sqrt((x[:len(x)//60*60].reshape(-1,60)**2).mean(1)); e=np.log1p(g*m); return np.maximum(np.r_[e[2:]-e[:-2],0,0],0)
lo=ons(dec("highpass=f=40,lowpass=f=120")); hi=ons(dec("highpass=f=1500")); N=min(len(lo),len(hi))
o=lo[:N]/lo.std()+.5*hi[:N]/hi.std(); w=int(fps*4); o=o/(np.convolve(o,np.ones(w)/w,'same')+.2)
o=np.convolve(o,[.25,.5,1,.5,.25],'same')
# DP: state = beat at frame t with interval p frames (float tempo via integer 5ms steps is coarse -> penalise change lightly)
P=np.arange(78,101); D=np.full((len(P),N),-1e9); B=np.zeros((len(P),N),np.int8); pen=np.abs(P[:,None]-P[None])*.35+((np.abs(P[:,None]-P[None])>1)*3)
for t in range(N):
    for j,p in enumerate(P):
        if t<p: D[j,t]=o[t]; B[j,t]=-1
    if t>=P[0]:
        ok=P<=t; q=np.where(ok)[0]; prev=D[:,t-P[q]]-pen[:,q]; k=prev.argmax(0); D[q,t]=o[t]+prev[k,np.arange(len(q))]-.0; B[q,t]=k
j,t=np.unravel_index(D[:,-100:].argmax(),(len(P),100)); t+=N-100; b=[]
while True:
    b.append(t); k=B[j,t]
    if k<0: break
    t-=P[j]; j=k
b=np.array(b[::-1])/fps+.005; np.save(f"b{n}.npy",b)
# smooth and report tempo and residual
iv=np.diff(b); s=np.convolve(np.pad(b-np.arange(len(b))*iv.mean(),8,'reflect',reflect_type='odd'),np.ones(17)/17,'valid')+np.arange(len(b))*iv.mean()
print(n,len(b),"beats first",b[:3],"last",b[-3:],"median bpm",round(60/np.median(iv),2),"resid ms",round(float(np.abs(b-s).mean()*1000),1))
print(" bpm per 20s",[round(float(60/np.diff(s)[(s[:-1]>=a)&(s[:-1]<a+20)].mean()),1) for a in range(0,int(b[-1])-5,20)])
# bar phase: novelty at candidate downbeats
spec=dec("anull"); F=[]
for x in b: 
    y=spec[int(x*sr):int(x*sr)+4800]; y=np.pad(y,(0,4800-len(y))); F.append(np.log1p(np.array([c.mean() for c in np.array_split(np.abs(np.fft.rfft(y))[:1900],24)])))
F=np.array(F); nov=np.array([np.abs(F[i:i+8].mean(0)-F[i-8:i].mean(0)).sum() if 8<=i<len(F)-8 else 0 for i in range(len(F))])
for a in range(0,len(b),128):
    z=nov[a:a+128]; pk=[i for i in range(1,len(z)-1) if z[i]>z[i-1] and z[i]>=z[i+1] and z[i]>np.percentile(z,85)]
    print(f"  {b[a]:.0f}s phase votes",np.bincount([(a+i)%4 for i in pk],weights=z[pk],minlength=4).round(1),"changes at",[(round(float(b[a+i]),1),(a+i)%4) for i in pk])

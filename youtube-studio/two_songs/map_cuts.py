import subprocess,numpy as np,json
w,h=96,54; x=np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i","src.bin","-vf",f"scale={w}:{h}","-pix_fmt","gray","-f","rawvideo","-"],capture_output=True).stdout,np.uint8).reshape(-1,h,w).astype(np.float32)
d=np.r_[0,np.abs(np.diff(x,axis=0)).mean((1,2))]; bar=240/140*30; N=len(x)
cut=[0]
for m in range(1,int(N/bar)+1):
    k=int(round(m*bar)); 
    if k+3>=N: break
    j=k-2+int(d[k-2:k+3].argmax()); nb=np.r_[d[j-6:j-1],d[j+2:j+7]]
    if d[j]>3.0*np.median(nb)+1.5: cut.append(j)
big=[i for i in range(1,N) if d[i]>12 and min(abs(i-c) for c in cut)>2]
cut.append(N); ln=np.diff(cut)/bar; print(N,"cuts",len(cut)-1,"bars hist",np.unique(ln.round(1),return_counts=True),"off-grid jumps",[round(i/30,2) for i in big][:20])
print("dup frames share",round(float((d[1:]<.02).mean()),3)); json.dump(cut,open("cuts.json","w"))
# group shots by look
mid=np.array([x[(a+b)//2] for a,b in zip(cut[:-1],cut[1:])]); 
open("sel","w").write("+".join(f"eq(n\\,{(a+b)//2})" for a,b in zip(cut[:-1],cut[1:])))

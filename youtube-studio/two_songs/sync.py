# real cuts in the finished file vs real kicks in its own sound
import subprocess,numpy as np,json
f="output/VIDEO2_RUN_THE_FLOOR.mp4"; P=json.load(open("VIDEO2_RUN_THE_FLOOR_plan.json"))
x=np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",f,"-vn","-af","highpass=f=35,lowpass=f=130","-ac","1","-ar","8000","-f","f32le","-"],capture_output=True).stdout,np.float32)
m=np.sqrt((x[:len(x)//40*40].reshape(-1,40)**2).mean(1)); e=np.log1p(100*m); o=np.maximum(e[3:]-e[:-3],0)
for a,b in ((30,110),(510,600),(980,1090)):
    v=np.frombuffer(subprocess.run(["ffmpeg","-v","error","-ss",str(a),"-t",str(b-a),"-i",f,"-vf","scale=64:36","-pix_fmt","gray","-f","rawvideo","-"],capture_output=True).stdout,np.uint8).reshape(-1,36,64).astype(float); d=np.abs(np.diff(v,axis=0)).mean((1,2)); r=[];miss=0
    for p in P[1:]:
        t=p[0]/30
        if a+1<t<b-1:
            k=int(round((t-a)*30))-1; j=k-3+int(d[k-3:k+4].argmax()); miss+=j!=k
            w=o[int((t-.15)*200):int((t+.15)*200)]
            if w.max()>.35: r.append((w.argmax()/200-.15+.0075)*1000)
    print(f"{a}-{b}s: cuts off planned frame {miss}, cuts with a clear kick {len(r)}, kick minus cut ms: median {np.median(r):.0f}, spread {np.percentile(r,10):.0f}..{np.percentile(r,90):.0f}")

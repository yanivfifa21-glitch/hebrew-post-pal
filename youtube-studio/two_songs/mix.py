import subprocess,numpy as np,wave,json,sys
sr=48000
G={"02":-.7,"03":-.3,"04":.4,"05":-.4}      # plain gain, every song to -14 LUFS
def dec(n): return np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",f"in/{n}.mp3","-vn","-ac","2","-ar",str(sr),"-f","f32le","-"],capture_output=True,check=True).stdout,np.float32).reshape(-1,2)*10**(G[n]/20)
def hp(x,f=180):  # keeps the outgoing song's bass out of the tail
    F=np.fft.rfft(x,axis=0); q=np.fft.rfftfreq(len(x),1/sr); return np.fft.irfft(F*((q/f)**4/(1+(q/f)**4))[:,None],len(x),axis=0)
def lift(x,end,db=3.5):  # quiet sung intro raised, back to normal just before its first strong kick
    t=np.arange(len(x))/sr; return x*10**(db*np.clip((end-t)/1.5,0,1)/20)[:,None]
# a: outgoing, leave at a_out (downbeat), land hit of b (b_hit) one bar later at a_in
def build(name,a,b,a_trim,a_lift,a_out,a_in,b_trim,b_hit,b_lift,b_end):
    A,B=lift(dec(a),a_lift),lift(dec(b),b_lift); s=lambda t:int(round(t*sr)); beat=.41 if a=="03" else .4535
    off=a_in-b_hit                       # mix time (in a's clock) where b's sample 0 sits
    n=s(off+b_end); o=np.zeros((n,2)); e=s(a_out); x=A[:e].copy(); x[-240:]*=np.linspace(1,0,240)[:,None]; o[:e]+=x
    tail=hp(A[s(a_out-beat):e]); tail[:200]*=np.linspace(0,1,200)[:,None]; tail[-200:]*=np.linspace(1,0,200)[:,None]
    for k in range(5): p=s(a_out+k*beat); m=min(len(tail),n-p); o[p:p+m]+=tail[:m]*.5*.55**k
    st=max(s(b_trim),0); y=B[st:s(b_end)].copy(); y[:96]*=np.linspace(0,1,96)[:,None]; p=s(off)+st; o[p:p+len(y)]+=y[:n-p]
    o=o[s(a_trim):]; pk=np.abs(o).max(); print(name,"len",round(len(o)/sr,3),"sample peak dB",round(20*np.log10(pk),2),"b starts(hit)",round(a_in-a_trim,2))
    w=wave.open(f"output/{name}_MIX.wav","wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(o+np.random.default_rng(1).uniform(-.5,.5,o.shape)/32768,-1,1)*32767).astype("<i2").tobytes()); w.close()
    ba,bb=np.load(f"b{a}.npy"),np.load(f"b{b}.npy"); g=np.r_[ba[ba<a_out-.1],bb[bb>b_hit-.1]+off]-a_trim
    np.save(f"grid_{name}.npy",g[g>=0]); json.dump(dict(len=len(o)/sr,second=a_in-a_trim,out=a_out-a_trim),open(f"{name}.json","w"))
b=np.load("b03.npy"); c=np.load("b04.npy"); nr=lambda g,t:float(g[np.abs(g-t).argmin()])
V=dict(VIDEO2=lambda:build("VIDEO2_RUN_THE_FLOOR","03","02",0,28,nr(b,538.63),nr(b,538.63),.1,1.85,16.05,557.95),
       VIDEO3=lambda:build("VIDEO3_GOLDEN_HOUR_GRIND","04","05",.08,31.6,nr(c,530.39),nr(c,530.39),.0,1.86,30.0,537.55))
V[sys.argv[1]]()

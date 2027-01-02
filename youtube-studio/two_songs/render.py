# render.py NAME [start end out.mp4]  - plans the whole video, renders all of it or a range, one encode
import sys,json,subprocess,random,numpy as np,cv2
from PIL import Image,ImageDraw,ImageFont,ImageFilter
name=sys.argv[1]; J=json.load(open(name+".json")); g=np.load(f"grid_{name}.npy"); fps=30; T=J["len"]; two=J["second"]; v2=name.startswith("VIDEO2"); sr=12000; SUB=540.0
def dec(af): return np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",f"output/{name}_MIX.wav","-af",af,"-ac","1","-ar",str(sr),"-f","f32le","-"],capture_output=True).stdout,np.float32)
a=dec("anull"); lo=dec("highpass=f=40,lowpass=f=120")
rms=lambda x,s,e:10*np.log10((x[int(s*sr):max(int(e*sr),int(s*sr)+10)]**2).mean()+1e-9)
e=np.r_[g[1:],T]; lev=np.array([rms(a,x,y) for x,y in zip(g,e)]); low=np.array([rms(lo,x,y) for x,y in zip(g,e)])
sm=lambda x:np.convolve(np.pad(x,4,'edge'),np.ones(8)/8,'valid')[:len(x)]
drop=(sm(low)>-18)&(sm(lev)>-15.5)
kick=np.array([np.clip((rms(lo,x,x+.09)-rms(lo,x-.06,x-.005))/9,0,1) if x>.1 else 1 for x in g])*(low>-24)
# spectrum change per beat -> section starts, so bars re-anchor to the music instead of counting for 18 minutes
F=np.array([np.log1p([c.mean() for c in np.array_split(np.abs(np.fft.rfft(np.pad(a[int(x*sr):int(x*sr)+4800],(0,max(0,4800-len(a[int(x*sr):int(x*sr)+4800])))))[:1900]),24)]) for x in g])
nov=np.array([np.abs(F[i:i+8].mean(0)-F[i-8:i].mean(0)).sum() if 8<=i<len(F)-8 else 0 for i in range(len(F))])
i2=int(np.abs(g-two).argmin()); sec=[0,i2]
for i in np.argsort(-nov):
    if nov[i]<np.percentile(nov,88): break
    if nov[i]==nov[max(0,i-3):i+4].max() and all(abs(i-s)>=12 for s in sec): sec.append(int(i))
sec=sorted(sec)+[len(g)]
cuts=[]  # (beat index, nbeats, drop)
for s,t in zip(sec[:-1],sec[1:]):
    i=s; k=0
    while i<t:
        d=bool(drop[i:i+8].mean()>.5); n=([4,4,8] if v2 else [4,8])[k%(3 if v2 else 2)] if d else 16
        if i==0 or (i==4): n=4                       # opening: two hard one-bar cuts
        if t-i-n<3: n=t-i
        cuts.append((i,n,d)); i+=n; k+=1
C=json.load(open("new/cuts.json")); SRC="new/src.bin"; NF=C[-1]
th=np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",SRC,"-vf","scale=48:27","-pix_fmt","rgb24","-f","rawvideo","-"],capture_output=True).stdout,np.uint8).reshape(-1,27,48,3).astype(np.float32)
shots=[dict(name=k,st=a,frames=b-a,look=cv2.GaussianBlur(th[a:b:6].mean(0),(7,7),0)) for k,(a,b) in enumerate(zip(C[:-1],C[1:]))]
head=[s["name"] for s in shots if s["st"]<5*fps]; tail=[s["name"] for s in shots if s["st"]+s["frames"]>SUB*fps]   # burned-in title / subscribe box
R=random.Random(7); use={s["name"]:0 for s in shots}; plan=[]; hist=[]; ST=1.16
L="rswkrxbpwkutxpokusrrbpkutowrkxtrsuopwbkrtpoxurwtrpxprsobrxkpwtosxrwukboswuktropsltqbdprstolrdpgsbrlxkdsblqhtdwbpuxrtgqrdubwrrxhhdsblkogswrdhgqxpsdlubpxsho"  # exercise of every shot, labelled by eye
assert len(L)==len(shots); mo=np.r_[9,np.abs(np.diff(th,axis=0)).mean((1,2,3))]
for c,s in zip(L,shots):
    s["scene"]=c; q=np.convolve(mo[s["st"]+1:s["st"]+s["frames"]],np.ones(15)/15,"valid"); k=0
    while k<len(q) and q[-1-k]<.4: k+=1
    if k>15 and s["frames"]-k-7>=45: s["cut"]=s["frames"]; s["frames"]-=k+7   # drop the frozen end of a shot
far=lambda s,k: all(s["scene"]!=shots[p]["scene"] for p in hist[-k:])
def put_shot(f0,f1,s):
    need=f1-f0; room=max(0,s["frames"]-need); plan.append((f0,f1,s["name"],s["st"],s["frames"])); use[s["name"]]+=1; hist.append(s["name"])
def pick(need,ban=""):
    c=[s for s in shots if s["name"] not in head+tail and s["frames"]*ST>=need and s["name"] not in hist[-25:] and s["scene"] not in ban]
    for k in (4,3,2,1):
        q=[s for s in c if far(s,k)]
        if q: break
    else: return None
    return min(q,key=lambda s:(use[s["name"]]+max(0,s["frames"]/need-1.3)*.5,R.random()))
fr=lambda i:int(round((g[i] if i<len(g) else T)*fps)); END=int(round(T*fps)); split=0
def span(i,j,first):
    """beats i..j: optional fixed opening, free middle, fixed subscribe ending"""
    global split
    tb=[max(4,int(round(shots[k]["frames"]/51.43))*4) for k in tail]; e=j-sum(tb); p=i
    if first:
        for k in head: n=max(4,int(round(shots[k]["frames"]/51.43))*4); put_shot(fr(p) if p else 0,fr(p+n),shots[k]); p+=n
    for a,n,d in cuts:
        b=min(a+n,e); a=max(a,p)
        if a<i or b<=a: continue
        if b-a<3 and plan: f0,_,k,st,L=plan[-1]; plan[-1]=(f0,fr(b),k,st,L); p=b; continue
        q=[(a,b)]
        while q:
            x,y=q.pop(0); s=pick(fr(y)-fr(x),[shots[k]["scene"] for k in tail] if e-y<12 else "")
            if s: put_shot(fr(x),fr(y),s)
            else: m=x+max(4,(y-x)//2//4*4); split+=1; assert x<m<y,(x,y); q=[(x,m),(m,y)]+q
        p=b
    for k,n in zip(tail,tb): put_shot(fr(p),fr(p+n) if p+n<j else fr(j),shots[k]); p+=n
span(0,i2,True); span(i2,len(g),False)
assert plan[0][0]==0 and plan[-1][1]==END and all(x[1]==y[0] and x[2]!=y[2] for x,y in zip(plan,plan[1:]))
from collections import Counter
off=[min(abs(p[0]/fps-g)) for p in plan[1:]]; cn=Counter(p[2] for p in plan)
sc="".join(shots[p[2]]["scene"] for p in plan); print("same exercise twice in a row:",sum(x==y for x,y in zip(sc,sc[1:]))); print(name,"cuts",len(plan),"split",split,"drop share",round(float(drop.mean()),2),"clips",len(cn),"most used",cn.most_common(3),"max cut-to-beat ms",round(max(off)*1000,1))
json.dump(plan,open(name+"_plan.json","w"))
# zoom pulse per frame
z=np.zeros(END+1); ds=sm(drop.astype(float))
for b,k,d in zip(g,kick,ds):
    f=np.arange(int(np.ceil(b*fps-.01)),min(END,int(b*fps)+14)); z[f]=np.maximum(z[f],k*(.016+.026*d)*np.exp(-np.maximum(f/fps-b,0)/.11))
W,H=1920,1080; SECOND="ONE MORE REP"; FT="../short/Anton.ttf"
def txt(t,size,xy,anchor,col):
    L=Image.new("RGBA",(W,H)); s=Image.new("RGBA",(W,H)); ft=ImageFont.truetype(FT,size); ImageDraw.Draw(s).text(xy,t,font=ft,anchor=anchor,fill=(0,0,0,210),stroke_width=3,stroke_fill=(0,0,0,210)); L=Image.alpha_composite(L,s.filter(ImageFilter.GaussianBlur(5))); ImageDraw.Draw(L).text(xy,t,font=ft,anchor=anchor,fill=col); x0,y0,x1,y1=L.getbbox(); q=np.asarray(L)[y0:y1,x0:x1].astype(np.float32); return x0,y0,x1,y1,q[...,[2,1,0]],q[...,3:]/255
def put(im,o,al=1.0):
    x0,y0,x1,y1,c,m=o; r=im[y0:y1,x0:x1]; r[:]=(r*(1-m*al)+c*m*al+.5).astype(np.uint8)

TF=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",75)
def label(t):  # same look as the title already burned into the source
    L=Image.new("RGBA",(W,H)); D=ImageDraw.Draw(L); D.rectangle((64,832,78,946),fill=(57,255,70,255))
    M=Image.new("RGBA",(W,H)); E=ImageDraw.Draw(M); x=0
    for c in t: E.text((x,912),c,font=TF,anchor="ls",fill=(255,255,255,255)); x+=TF.getlength(c)+10.5
    L.alpha_composite(M.resize((int(W*.8),H),Image.LANCZOS),(108,0)); return L
L=label(SECOND); x0,y0,x1,y1=L.getbbox(); q=np.asarray(L)[y0:y1,x0:x1].astype(np.float32); tit=[(x0,y0,x1,y1,q[...,[2,1,0]],q[...,3:]/255)]
if len(sys.argv)<3: sys.exit()
A,B,out=(0,END,f"output/{name}.mp4") if sys.argv[2]=="full" else (int(float(sys.argv[2])*fps),min(END,int(float(sys.argv[3])*fps)),sys.argv[4])
enc=subprocess.Popen(["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","bgr24","-s","1920x1080","-r","30","-i","-","-ss",f"{A/fps:.6f}","-t",f"{(B-A)/fps:.6f}","-i",f"output/{name}_MIX.wav","-map","0:v","-map","1:a","-vf","scale=out_color_matrix=bt709:out_range=tv,format=yuv420p","-c:v","libx264","-profile:v","high","-preset","veryfast" if sys.argv[2]!="full" else "fast","-crf","18","-g","60","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:a","aac","-b:a","320k","-ar","48000","-movflags","+faststart",out],stdin=subprocess.PIPE)
LX,LY=1790,1012  # zoom around the burned-in logo so it stays put
for f0,f1,nm,st,L in plan:
    x,y=max(f0,A),min(f1,B)
    if x>=y: continue
    sp=min(1,L/(f1-f0)); ix=[st+min(L-1,int((f-f0)*sp+1e-6)) for f in range(x,y)]
    r=subprocess.Popen(["ffmpeg","-v","error","-ss",f"{max(0,(ix[0]-.5)/fps):.4f}","-i",SRC,"-frames:v",str(ix[-1]-ix[0]+1),"-f","rawvideo","-pix_fmt","bgr24","-"],stdout=subprocess.PIPE); at=ix[0]-1
    for f,w in zip(range(x,y),ix):
        while at<w: b=r.stdout.read(W*H*3); at+=1
        assert len(b)==W*H*3,(nm,f)
        s=1+z[f]; im=cv2.warpAffine(np.frombuffer(b,np.uint8).reshape(H,W,3),np.float32([[s,0,LX*(1-s)],[0,s,LY*(1-s)]]),(W,H),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        for o,t0 in zip(tit,(two,)):
            t=f/fps-t0
            if 0<=t<4: put(im,o,min(1,t/.25,(4-t)/.35))
        enc.stdin.write(im.tobytes())
    r.stdout.close(); r.wait()
enc.stdin.close(); assert enc.wait()==0; print("done",out)

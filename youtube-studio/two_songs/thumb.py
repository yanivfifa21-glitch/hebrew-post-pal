import sys,subprocess; sys.path.insert(0,'/home/user/hebrew-post-pal/youtube-studio')
import numpy as np, make_titles as m
from PIL import Image, ImageFilter
F='/tmp/claude-0/s/945601171591/scratchpad/short/Anton.ttf'
def go(t,z,cx,cy,X,Y,out):   # source point (cx,cy) lands at (X,Y) with zoom z
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(t),"-i","new/src.bin","-frames:v","1","new/tf.png"],check=True)
    im=Image.open("new/tf.png").convert("RGB"); im.paste(im.crop((1560,900,1900,960)),(1560,975)) # covers the burned-in logo
    im=im.resize((int(1920*z),int(1080*z)),Image.LANCZOS); bg=Image.new("RGB",(1920,1080)); bg.paste(im,(int(X-cx*z),int(Y-cy*z)))
    a=np.asarray(bg.filter(ImageFilter.UnsharpMask(3,70,2)),np.float32)/255; a=np.clip(a**.78*1.12,0,1)
    a*=(1-np.clip((m.XX-800)/380,0,1)*.9)[...,None]; a+=(np.exp(-((m.XX-1420)/520)**2-((m.YY-430)/430)**2)*.2)[...,None]*m.GREEN
    for w,box,c in (("RUN THE",(900,50,1870,410),0),("FLOOR",(900,450,1870,830),1),("18 MIN",(900,890,1190,1010),2),("SETFREQ",(1240,905,1500,995),1)):
        k=m.fit(w,F,box); rgb,al,face=m.steel(k)
        if c: rgb=np.where(face[...,None]>.5,(np.array([.22,1,.08]) if c==1 else np.ones(3))*face[...,None]*(1 if c==2 else .8+.3*np.clip(rgb.mean(2,keepdims=True),0,1)),rgb)
        a=a*(1-.75*m.soft(k.filter(ImageFilter.MaxFilter(15)),10))[...,None]; a=a+(m.soft(k,30)*.45)[...,None]*m.GREEN*(c<2); a=a*(1-al[...,None])+rgb
    Image.fromarray((np.clip(a,0,1)*255).astype(np.uint8)).resize((1280,720),Image.LANCZOS).save(out,quality=93)
go(313,1.75,1045,560,440,400,"output/VIDEO2_thumbnail_A.jpg"); go(394.3,1.55,965,350,470,420,"output/VIDEO2_thumbnail_B.jpg")

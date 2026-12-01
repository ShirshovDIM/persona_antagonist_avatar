"""Silent before/after movement review. The separate group presentation keeps its complete dialogue."""
import argparse
from pathlib import Path
import subprocess
from PIL import Image,ImageDraw,ImageFont


def make(old,new,dest,fontdir):
    reg,bold=(fontdir/"segoeui.ttf",fontdir/"segoeuib.ttf") if (fontdir/"segoeui.ttf").is_file() else (fontdir/"DejaVuSans.ttf",fontdir/"DejaVuSans-Bold.ttf")
    def face(size,heavy=False):
        return ImageFont.truetype(str(bold if heavy else reg),size,layout_engine=ImageFont.Layout.BASIC)
    sm,lg,caption=face(18,True),face(33,True),face(23)
    scenes=[
        ("tea",1,58,"01   Чашка","Пальцы ложатся на ручку до того, как чашка отрывается от опоры.",
         (45,120,384,459),(12,123,371,482)),
        ("director",3,52,"02   Бейдж","Большой и указательный держат угол, не закрывая надпись.",
         (103,111,459,467),(105,117,461,473)),
        ("wait",2,65,"03   Спальник","Правая толкает рулон. Левая встречает его с другой стороны.",
         (22,180,482,510),(18,194,482,510)),
    ]
    pipe=subprocess.Popen(["ffmpeg","-hide_banner","-loglevel","error","-n","-f","rawvideo","-pix_fmt","rgb24",
        "-s","1120x660","-r","24","-i","-","-an","-vf","scale=out_color_matrix=bt709,format=yuv420p",
        "-c:v","libx264","-preset","fast","-crf","18","-colorspace","bt709","-color_trc","bt709",
        "-color_primaries","bt709","-movflags","+faststart",str(dest)],stdin=subprocess.PIPE)
    for shot,lo,hi,title,sub,left,right in scenes:
        card=Image.new("RGB",(1120,660),"#152025");g=ImageDraw.Draw(card)
        g.text((44,20),"FALSE BOTTOM   /   ЭТЮД КИСТЕЙ",font=sm,fill="#a4bbaf")
        g.text((44,51),title,font=lg,fill="#eff2ec")
        g.text((48,110),"ДО",font=sm,fill="#a4b3b1");g.text((576,110),"СЕЙЧАС",font=sm,fill="#a2debf")
        g.text((46,593),sub,font=caption,fill="#dfebe6")
        for i in range(lo,hi+1):
            im=card.copy()
            for x,root,rect in ((46,old,left),(576,new,right)):
                with Image.open(root/"frames"/shot/f"f-{i:04}.jpg") as pic:
                    clip=pic.crop(rect);clip.thumbnail((495,429),Image.Resampling.LANCZOS)
                    # Images mostly upscale; never stretch a hand by a different X / Y factor.
                    ratio=min(495/clip.width,429/clip.height)
                    clip=clip.resize((round(clip.width*ratio),round(clip.height*ratio)),Image.Resampling.LANCZOS)
                im.paste(clip,(x+(495-clip.width)//2,145+(429-clip.height)//2))
            pipe.stdin.write(im.tobytes())
    pipe.stdin.close()
    if pipe.wait():raise RuntimeError("Hand comparison render failed")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("old","new","dest"):ap.add_argument(k,type=Path)
    ap.add_argument("--font-dir",type=Path,default=Path("C:/Windows/Fonts"))
    a=ap.parse_args();make(a.old,a.new,a.dest,a.font_dir)

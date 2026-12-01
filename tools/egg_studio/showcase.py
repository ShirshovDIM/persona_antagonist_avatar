"""One group episode, not a highlights reel. Read the actual offline handler rehearsal."""
import argparse
import json
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageOps

from cues import FPS, FRAMES, DIALOGUE

W,H=1280,720
ROLL=132                       # 5.5 s of conversation before the received note
INK="#edf1ed"; MUTED="#a6b7b3"; GREEN="#98d2b5"; WARM="#edb190"


def fonts(folder):
    windows=(folder/"segoeui.ttf",folder/"segoeuib.ttf")
    linux=(folder/"DejaVuSans.ttf",folder/"DejaVuSans-Bold.ttf")
    regular,bold=windows if windows[0].is_file() else linux
    return {k:ImageFont.truetype(str(bold if b else regular),s,layout_engine=ImageFont.Layout.BASIC) for k,b,s in
            (("mini",0,18),("small",1,19),("label",1,22),("body",0,32),("title",1,48),("sub",1,28))}


def run(work,output,fontdir):
    data=json.loads((work/"show-lines.json").read_text(encoding="utf8"))["wait"]
    first,ack,jump,second,answer=data
    assert answer["kind"]=="video" and answer["value"]=="wait.mp4"
    f=fonts(fontdir)
    background=Image.new("RGB",(W,H))
    p=ImageDraw.Draw(background)
    for y in range(H):
        k=y/H;p.line((0,y,W,y),fill=(int(21-k*8),int(32-k*11),int(36-k*11)))
    p.rectangle((54,54,60,86),fill=WARM)
    p.text((76,54),"FALSE BOTTOM",font=f["label"],fill=INK)
    p.text((1230,59),"ТЕЛЕГРАМ  /  РЕПЕТИЦИЯ",anchor="ra",font=f["small"],fill=MUTED)
    p.line((54,104,1228,104),fill="#455355")
    p.text((59,129),"Через пять минут",font=f["title"],fill=INK)
    p.text((61,195),"Групповой чат  ·  в ответ Антагонисту",font=f["mini"],fill=MUTED)
    p.line((641,137,641,645),fill="#34464a")
    p.text((60,654),"Сцена сыграна вымышленными участниками. Ответы — из обработчика бота.",
           font=f["mini"],fill=MUTED)
    def bubble(draw,x,y,w,who,line,actor=False):
        draw.text((x+3,y),who,font=f["small"],fill=GREEN if actor else WARM)
        draw.rounded_rectangle((x,y+32,x+w,y+91),16,fill="#29413d" if actor else "#2d3538")
        draw.text((x+17,y+38),line,font=f["body"],fill=INK)
    mask=Image.new("L",(440,440)); ImageDraw.Draw(mask).ellipse((0,0,439,439),fill=255)
    port=Image.open(work/"frames"/"senior"/"f-0008.jpg").convert("RGB")
    port=ImageOps.fit(port.crop((104,63,405,364)),(440,440))
    port=Image.blend(port,Image.new("RGB",port.size,(20,30,32)),.27)
    args=["ffmpeg","-v","error","-n","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
          "-r",str(FPS),"-i","-","-i",str(work/"wait-mix.wav"),"-filter_complex",
          f"[1:a]adelay={round(ROLL/FPS*1000)},apad=pad_dur=0.25[a]","-map","0:v","-map","[a]",
          "-vf","scale=out_color_matrix=bt709,format=yuv420p","-color_range","tv","-colorspace","bt709",
          "-color_trc","bt709","-color_primaries","bt709","-c:v","libx264","-preset","fast","-crf","19",
          "-c:a","aac","-b:a","112k","-ac","1","-shortest","-movflags","+faststart",str(output)]
    with subprocess.Popen(args,stdin=subprocess.PIPE) as pipe:
        for frame in range(ROLL+FRAMES["wait"]+6):
            im=background.copy();d=ImageDraw.Draw(im); t=frame/FPS
            if t>=.12:bubble(d,60,245,343,first["who"],first["line"])
            if t>=1.30:bubble(d,200,350,285,ack["who"],ack["value"],True)
            if t>=2.80:
                d.line((64,480,142,480),fill="#586962")
                d.text((155,466),f'{jump["later_minutes"]} минут спустя',font=f["mini"],fill=GREEN)
            if t>=3.70:bubble(d,60,510,327,second["who"],second["line"])
            n=frame-ROLL
            d.text((927,124),"АНТАГОНИСТ" if n<0 else "ВИДЕОСООБЩЕНИЕ  ·  0:05",anchor="ma",font=f["small"],fill=GREEN)
            if n<0:
                picture=port
            else:
                idx=min(n+1,FRAMES["wait"])
                with Image.open(work/"frames"/"wait"/f"f-{idx:04}.jpg") as src:
                    picture=src.resize((440,440),Image.Resampling.LANCZOS)
            im.paste(picture,(707,168),mask);d.ellipse((704,165,1149,610),outline="#52615a",width=2)
            if n>=0:
                d.arc((704,165,1149,610),-90,-90+360*min(1,(n+1)/FRAMES["wait"]),fill=GREEN,width=4)
            if DIALOGUE["wait"][0][0]<=n/FPS<=4.68:
                d.text((926,627),"Как выйдете — разбудите.",anchor="ma",font=f["sub"],fill=INK)
            pipe.stdin.write(im.tobytes())
        pipe.stdin.close()
        if pipe.wait():raise RuntimeError("Showcase encode failed")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("work",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--font-dir",type=Path,default=Path("C:/Windows/Fonts"));a=p.parse_args()
    run(a.work,a.output,a.font_dir)

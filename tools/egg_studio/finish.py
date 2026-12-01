"""Mix the approved voice and quiet original foley. Package pre-rendered, Telegram-ready notes."""
import argparse
import json
from pathlib import Path
import subprocess
import wave
import numpy as np

from cues import DIALOGUE, FPS, FRAMES

RATE=48000


def speech(path):
    with wave.open(str(path)) as w:
        if (w.getnchannels(),w.getsampwidth())!=(1,2): raise ValueError("Expected mono PCM16 cast audio")
        sr=w.getframerate()
        y=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(float)/32768
    return np.interp(np.arange(round(len(y)*RATE/sr))*sr/RATE,np.arange(len(y)),y)


def mix(work,shot):
    rng=np.random.default_rng(1707)
    size=round(RATE*FRAMES[shot]/FPS)
    out=np.zeros(size)
    def place(start,y):
        i=round(start*RATE)
        if i+len(y)>len(out): raise ValueError("A cue extends past picture lock: "+shot)
        out[i:i+len(y)]+=y
    def air(t,d,level,smooth=19):
        n=round(d*RATE);u=np.arange(n)/n
        hiss=np.convolve(rng.normal(size=n),np.ones(smooth)/smooth,mode="same")
        place(t,level*hiss*np.sin(np.pi*u)**1.6)
    def ring(t,hz,d,level):
        u=np.arange(round(d*RATE))/RATE
        y=level*np.sin(2*np.pi*hz*u)*np.exp(-u/(d/6))*np.minimum(1,u/.003)
        place(t,y)
    def step(t):
        ring(t,89,.13,.033);air(t,.14,.035,23)
    for start,name in DIALOGUE[shot]:
        place(start,speech(work/"audio"/(name+".wav")))
    if shot=="tea":
        ring(.24,1310,.10,.016);air(3.07,.30,.046,32)
        # Only a small draw of tea and swallow once the camera is looking away.
        air(3.90,.32,.120,12)
        g=np.arange(round(.25*RATE))/RATE
        sip=.045*np.sin(2*np.pi*(365*g-430*g*g))*np.sin(np.pi*g/.25)**2
        place(4.16,sip);ring(4.52,1260,.21,.027);ring(4.52,2270,.13,.010)
    elif shot=="senior":
        for t in (1.13,1.56,2.52,2.91):step(t)
        ring(3.22,715,.058,.014)
    elif shot=="wait":
        air(.26,.40,.067,13);air(.65,.66,.082,13);air(1.34,.64,.055,10);step(1.96)
    else:
        air(.48,.42,.048,14);ring(.91,1190,.08,.021);ring(.975,740,.07,.012)
    if not np.isfinite(out).all() or abs(out).max()>=1:raise ValueError("Bad final audio")
    return out


def finish(work, notes):
    notes.mkdir(exist_ok=True,parents=True)
    report={}
    for shot,frames in FRAMES.items():
        imgs=sorted((work/"frames"/shot).glob("f-*.jpg"))
        if len(imgs)!=frames:raise ValueError(f"{shot}: expected {frames} frames, got {len(imgs)}")
        samples=mix(work,shot)
        wav=work/(shot+"-mix.wav")
        with wave.open(str(wav),"wb") as w:
            w.setparams((1,2,RATE,0,"NONE","not compressed"))
            w.writeframes(np.rint(samples*32767).astype("<i2").tobytes())
        out=notes/(shot+".mp4")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-n","-framerate",str(FPS),"-start_number","1",
            "-i",str(work/"frames"/shot/"f-%04d.jpg"),"-i",str(wav),"-map","0:v","-map","1:a",
            "-vf","scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p",
            "-c:v","libx264","-crf","18","-preset","fast","-pix_fmt","yuv420p",
            "-color_range","tv","-colorspace","bt709","-color_trc","bt709","-color_primaries","bt709","-c:a","aac","-b:a","96k",
            "-map_metadata","-1","-movflags","+faststart",str(out)],check=True)
        data=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(out)]))
        v,a=data["streams"]
        assert (v["codec_name"],v["width"],v["height"],v["pix_fmt"],int(v["nb_frames"]))==("h264",512,512,"yuv420p",frames)
        assert a["codec_name"]=="aac" and int(a["channels"])==1 and abs(float(a["duration"])-frames/FPS)<.06
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(out),"-f","null","-"],check=True)
        report[shot]={"seconds":frames/FPS,"bytes":out.stat().st_size,"frames":frames,"decoded":True,
                      "dialogue":[word for _,word in DIALOGUE[shot]]}
    (work/"verified-notes.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("work",type=Path);p.add_argument("notes",type=Path)
    a=p.parse_args();print(json.dumps(finish(a.work,a.notes),indent=2))

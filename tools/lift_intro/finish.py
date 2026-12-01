"""Mix original dialogue and practical sound, encode only the newly rendered lift frames."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile
import wave
import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

SR, FPS, FRAMES = 48000, 24, 228
DURATION=FRAMES/FPS


def mix(audio,destination):
    rng=np.random.default_rng(303)
    track=np.zeros(round(SR*DURATION))
    def time(d):return np.arange(round(d*SR))/SR
    def put(t,signal):
        start=round(t*SR);end=min(len(track),start+len(signal))
        track[start:end]+=signal[:end-start]
    def noise(n,band):
        v=sosfilt(butter(2,band,btype="bandpass",fs=SR,output="sos"),rng.standard_normal(n))
        return v/max(.001,np.max(abs(v)))
    def bell(start,hz,level):
        t=time(.69)
        env=(1-np.exp(-t*125))*np.exp(-t*7.6)
        put(start,level*env*(np.sin(2*np.pi*hz*t)+.28*np.sin(2*np.pi*hz*2.02*t)))
    bell(.04,624,.035)
    # Short events rather than an always-on noise track.
    for i,at in enumerate((.20,.62,1.06,1.44)):
        t=time(.19);env=(1-np.exp(-t*185))*np.exp(-t*23)
        thud=np.sin(2*np.pi*(79*t-20*t*t))
        put(at,(.032+.003*i)*env*(.70*thud+.65*noise(len(t),(120,1650))))
    for name,at,db,peak in (("passenger",.51,-18.9,-3.0),("hold",2.96,-18.6,-2.4),("button",6.34,-18.9,-2.6)):
        with wave.open(str(audio/(name+".wav"))) as w:
            if w.getnchannels()!=1 or w.getsampwidth()!=2:raise ValueError("Expected mono 16-bit takes")
            rate=w.getframerate();y=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(float)/32768
        ratio=math.gcd(SR,rate);y=resample_poly(y,SR//ratio,rate//ratio)
        if not len(y) or len(y)>SR*3.4 or np.max(abs(y))<.01:raise ValueError("Silent or unexpectedly long line")
        y*=min(10**(db/20)/np.sqrt(np.mean(y*y)),10**(peak/20)/np.max(abs(y)))
        put(at,y)
        # A short early reflection places each actor in the lift or in the hall; no long reverb.
        put(at+(.029 if name=="passenger" else .017),y*(.076 if name=="passenger" else .053))
    t=time(.080);put(4.99,.074*np.exp(-t*96)*(np.sin(2*np.pi*811*t)+.55*noise(len(t),(740,4700))))
    t=time(2.57)
    env=np.clip(t/.35,0,1)*np.clip((2.57-t)/.43,0,1)
    put(5.57,env*(.015*noise(len(t),(300,2000))+.009*np.sin(2*np.pi*(87*t+1.7*t*t))))
    t=time(.22);put(8.10,.062*np.exp(-t*29)*(np.sin(2*np.pi*94*t)+.35*noise(len(t),(190,3900))))
    bell(8.66,835,.030)
    track*=min(1.,.92/np.max(abs(track)))
    with wave.open(str(destination),"wb") as out:
        out.setparams((1,2,SR,0,"NONE","not compressed"))
        out.writeframes(np.round(track*32767).astype("<i2").tobytes())


def finish(frames,audio,out):
    if out.exists():raise ValueError("Choose a new destination MP4")
    expected={f"f-{n:04}.jpg" for n in range(1,FRAMES+1)}
    if {f.name for f in frames.glob("f-*.jpg")}!=expected:
        raise ValueError("Incomplete render; cannot substitute previous footage")
    with tempfile.TemporaryDirectory() as tmp:
        soundtrack=Path(tmp)/"lift.wav";mix(audio,soundtrack)
        args=["ffmpeg","-nostdin","-loglevel","error","-n","-framerate",str(FPS),"-start_number","1",
              "-i",str(frames/"f-%04d.jpg"),"-i",str(soundtrack),"-map","0:v","-map","1:a","-map_metadata","-1",
              "-vf","scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
              "-c:v","libx264","-preset","slow","-crf","18","-colorspace","bt709","-color_trc","bt709",
              "-color_primaries","bt709","-c:a","aac","-b:a","112k","-movflags","+faststart",str(out)]
        subprocess.run(args,check=True)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format",
                                             "-of","json",str(out)]))
    v,a=info["streams"]
    if not(v["codec_name"]=="h264" and int(v["nb_frames"])==FRAMES and v["width"]==720 and v["height"]==900
           and a["codec_name"]=="aac" and abs(float(info["format"]["duration"])-DURATION)<.005):
        raise RuntimeError("Unexpected delivery format")
    subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(out),"-f","null","-"],check=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("frames","audio","out"):p.add_argument(name,type=Path)
    a=p.parse_args();finish(a.frames,a.audio,a.out)
